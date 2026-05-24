import asyncio
import logging
import re
from dataclasses import dataclass, field

from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command
from aiogram.types import Message

from .ai import StoryAI
from .config import load_config
from .database import Database

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("story_architect")

router = Router()
db: Database
story_ai: StoryAI


@dataclass
class InterviewState:
    mode: str
    step_index: int = 0
    data: dict[str, str] = field(default_factory=dict)
    project_id: int | None = None
    active_piece: str = ""


current_projects: dict[int, int] = {}
interviews: dict[int, InterviewState] = {}

ROOT_PIECES = [
    ("1", "기"),
    ("2", "승"),
    ("3", "전"),
    ("4", "결"),
]

FOUNDATION_STEPS = [
    ("title", "어떤 글을 쓰고 싶으신가요? 먼저 가제목을 주세요."),
    ("genre_tone", "장르와 톤은 어떤 쪽인가요? 예: 로맨틱 코미디, 미스터리 멜로, 휴먼 드라마."),
    ("premise", "한 줄로 말하면 어떤 이야기인가요?"),
    ("intent", "기획의도는 무엇인가요? 관객이 무엇을 느끼거나 생각하길 바라나요?"),
    ("references", "참조하고 싶은 영화, 드라마, 소설, 실제 사건을 3~4개 적어주세요."),
    ("protagonist_want", "주인공은 겉으로 무엇을 원하고, 속으로는 무엇을 원하나요?"),
    ("protagonist_flaw", "주인공의 결핍, 약점, 반복해서 틀리는 습관은 무엇인가요?"),
    ("main_relationship", "가장 중요한 상대 인물은 누구이고, 둘은 왜 끌리고 왜 충돌하나요?"),
    ("villain", "빌런 또는 방해 세력은 누구인가요? 그 사람 입장에서는 무엇을 원하나요?"),
    ("supporting_characters", "다른 출연 캐릭터들을 적어주세요. 이름이 없어도 역할만 적어도 됩니다."),
    ("ending_emotion", "마지막에 관객에게 남기고 싶은 감정은 무엇인가요? 웃음, 먹먹함, 통쾌함, 불안, 해방감처럼요."),
    ("foreshadowing", "반드시 쓰고 싶은 복선, 물건, 약속, 비밀, 상처, 장소가 있나요?"),
    ("avoid_cliche", "피하고 싶은 클리셰나 절대 하지 말아야 할 표현 방식이 있나요?"),
]

HELP = """Story Architect

/start - 새 작품 인터뷰 시작
/projects - 저장된 프로젝트 목록
/use 번호 - 기존 프로젝트 선택
/plan - 기승전결 작업판 시작
/status - 번호가 붙은 현재 구조 보기
/split 번호 - 해당 조각을 다시 4개로 쪼개기
/ask 요청 - 현재 설계를 바탕으로 AI와 상의
/export - 전체 설계 복사본 보기

대화 중에는 "결부터", "1.2 쪼개기", "바꾸자", "전체 구조", "다음 추천"처럼 말해도 됩니다.
"""


def allowed(message: Message) -> bool:
    config = load_config()
    user = message.from_user
    return bool(user) and (not config.allowed_telegram_ids or user.id in config.allowed_telegram_ids)


@router.message(Command("start"))
async def start(message: Message) -> None:
    if not allowed(message):
        await message.answer("허용된 사용자만 사용할 수 있어요.")
        return
    interviews[message.from_user.id] = InterviewState(mode="foundation")
    await message.answer(FOUNDATION_STEPS[0][1])


@router.message(Command("help"))
async def help_message(message: Message) -> None:
    if allowed(message):
        await message.answer(HELP)


@router.message(Command("projects"))
async def projects(message: Message) -> None:
    if not allowed(message):
        return
    rows = db.list_projects(message.from_user.id)
    if not rows:
        await message.answer("아직 프로젝트가 없어요. /start 로 새 작품을 시작해 주세요.")
        return
    await message.answer("\n".join(f"#{row['id']} {row['title']} - {row['premise'][:60]}" for row in rows))


@router.message(Command("use"))
async def use_project(message: Message) -> None:
    if not allowed(message):
        return
    raw = message.text.removeprefix("/use").strip().lstrip("#")
    if not raw.isdigit():
        await message.answer("형식: /use 프로젝트번호")
        return
    project_id = int(raw)
    project = db.get_project(project_id, message.from_user.id)
    if not project:
        await message.answer("프로젝트를 찾지 못했어요.")
        return
    current_projects[message.from_user.id] = project_id
    interviews[message.from_user.id] = InterviewState(mode="workspace", project_id=project_id)
    await message.answer(f"현재 프로젝트: #{project_id} {project['title']}")
    await _send_next_menu(message, project_id)


@router.message(Command("plan"))
async def plan(message: Message) -> None:
    if not allowed(message):
        return
    project_id = _current_project_id(message)
    if not project_id:
        await _ask_for_project(message)
        return
    _ensure_root_pieces(project_id)
    interviews[message.from_user.id] = InterviewState(mode="workspace", project_id=project_id)
    await message.answer(
        "기승전결 작업판을 만들었어요.\n\n"
        "어느 조각부터 설계할까요?\n"
        "예: 결부터 / 기부터 / 3 쪼개기 / 4 쪼개기 / 전체 구조"
    )


@router.message(Command("status"))
async def status(message: Message) -> None:
    if not allowed(message):
        return
    project_id = _current_project_id(message)
    if not project_id:
        await _ask_for_project(message)
        return
    _ensure_root_pieces(project_id)
    await message.answer(_structure_text(project_id))


@router.message(Command("split"))
async def split_command(message: Message) -> None:
    if not allowed(message):
        return
    project_id = _current_project_id(message)
    if not project_id:
        await _ask_for_project(message)
        return
    selector = message.text.removeprefix("/split").strip()
    await _start_split(message, project_id, selector)


@router.message(Command("ask"))
async def ask(message: Message) -> None:
    if not allowed(message):
        return
    project_id = _current_project_id(message)
    if not project_id:
        await _ask_for_project(message)
        return
    task = message.text.removeprefix("/ask").strip()
    if not task:
        await message.answer("형식: /ask 요청 내용")
        return
    await _ai_conversation(message, project_id, task)


@router.message(Command("export"))
async def export(message: Message) -> None:
    if not allowed(message):
        return
    project_id = _current_project_id(message)
    if not project_id:
        await _ask_for_project(message)
        return
    project = db.get_project(project_id, message.from_user.id)
    sections = db.sections(project_id)
    notes = db.notes(project_id)
    body = [f"# {project['title']}", project["premise"], ""]
    for section in sections:
        body.append(f"## {section['section_type']} - {section['title']}")
        body.append(section["body"])
        body.append("")
    if notes:
        body.append("## 컨시스턴시 메모")
        for note in notes:
            body.append(f"- {note['note_type']}: {note['body']}")
    for part in _chunk("\n".join(body)):
        await message.answer(part)


@router.message(F.text)
async def free_text(message: Message) -> None:
    if not allowed(message):
        return
    state = interviews.get(message.from_user.id)
    project_id = _current_project_id(message)

    if state and state.mode == "foundation":
        await _handle_foundation_answer(message, state)
        return

    if not project_id:
        await message.answer("작품을 시작하려면 /start 를 보내주세요.")
        return

    _ensure_root_pieces(project_id)
    if not state:
        state = InterviewState(mode="workspace", project_id=project_id)
        interviews[message.from_user.id] = state

    if state.mode == "awaiting_split":
        await _handle_split_answer(message, state)
        return
    if state.mode == "awaiting_revision":
        await _handle_revision_answer(message, state)
        return

    await _handle_workspace_text(message, state, project_id)


async def _handle_foundation_answer(message: Message, state: InterviewState) -> None:
    text = message.text.strip()
    user_id = message.from_user.id
    key, _ = FOUNDATION_STEPS[state.step_index]
    state.data[key] = text
    state.step_index += 1

    if state.step_index < len(FOUNDATION_STEPS):
        await message.answer(FOUNDATION_STEPS[state.step_index][1])
        return

    project_id = db.create_project(user_id, state.data["title"], state.data["premise"])
    current_projects[user_id] = project_id
    db.update_project_field(project_id, user_id, "intent", state.data.get("intent", ""))
    db.update_project_field(project_id, user_id, "references_text", state.data.get("references", ""))

    saved_sections = [
        ("foundation", "장르와 톤", state.data.get("genre_tone", "")),
        ("character", "주인공의 욕망", state.data.get("protagonist_want", "")),
        ("character", "주인공의 결핍", state.data.get("protagonist_flaw", "")),
        ("relationship", "메인 관계", state.data.get("main_relationship", "")),
        ("villain", "방해 세력", state.data.get("villain", "")),
        ("character", "다른 출연 캐릭터", state.data.get("supporting_characters", "")),
        ("ending", "결말의 감정", state.data.get("ending_emotion", "")),
        ("foreshadowing", "반드시 쓸 복선", state.data.get("foreshadowing", "")),
        ("guardrail", "피할 클리셰", state.data.get("avoid_cliche", "")),
    ]
    for section_type, title, body in saved_sections:
        if body:
            db.add_section(project_id, section_type, title, body)

    _ensure_root_pieces(project_id)
    interviews[user_id] = InterviewState(mode="workspace", project_id=project_id)
    await message.answer(
        f"프로젝트를 만들었어요. #{project_id} {state.data['title']}\n\n"
        "이제 인터뷰를 이어가며 전체를 번호 조각으로 나눠갈게요."
    )
    await _send_next_menu(message, project_id)


async def _handle_workspace_text(message: Message, state: InterviewState, project_id: int) -> None:
    text = message.text.strip()
    normalized = text.replace(" ", "")
    action = _menu_action(text)

    if action == "split":
        if state.active_piece:
            await _start_split(message, project_id, state.active_piece)
        else:
            await message.answer("어느 조각부터 쪼갤까요? 예: 결부터, 1부터, 2.3부터")
        return

    if action == "select":
        await message.answer("어느 조각으로 갈까요? 예: 결부터, 전으로 가자, 1.2로 가자")
        return

    if action == "revise":
        piece = _find_piece(project_id, state.active_piece) if state.active_piece else None
        if not piece:
            await message.answer("어느 조각을 바꿀까요? 예: 1.2 수정, 결 수정")
            return
        state.mode = "awaiting_revision"
        await message.answer(f"{piece['title']}을 어떻게 바꿀까요? 바꾸고 싶은 방향을 그대로 말해주세요.")
        return

    if action == "structure":
        await message.answer(_structure_text(project_id))
        await _send_next_menu(message, project_id, state.active_piece)
        return

    if action == "recommend":
        await _recommend_next(message, project_id)
        return

    if _wants_structure(text):
        await message.answer(_structure_text(project_id))
        await _send_next_menu(message, project_id, state.active_piece)
        return

    if _wants_change(text):
        piece = _find_piece(project_id, state.active_piece) if state.active_piece else None
        if not piece:
            await message.answer("어느 조각을 바꿀까요? 예: 1.2 수정, 결 수정")
            return
        state.mode = "awaiting_revision"
        await message.answer(f"{piece['title']}을 어떻게 바꿀까요? 바꾸고 싶은 방향을 그대로 말해주세요.")
        return

    if "추천" in normalized:
        await _recommend_next(message, project_id)
        return

    if "부터" in normalized:
        selector = _selector_from_text(text)
        piece = _find_piece(project_id, selector)
        if piece:
            state.active_piece = piece["number"]
            await message.answer(f"좋아요. {piece['title']}부터 잡아볼게요.")
            await _send_next_menu(message, project_id, state.active_piece)
            return

    if _wants_split(text):
        selector = _selector_from_text(text) or state.active_piece
        await _start_split(message, project_id, selector)
        return

    piece = _find_piece(project_id, _selector_from_text(text))
    if piece:
        state.active_piece = piece["number"]
        await message.answer(f"{piece['title']}을 선택했어요.")
        await _send_next_menu(message, project_id, state.active_piece)
        return

    await _ai_conversation(message, project_id, text)


async def _start_split(message: Message, project_id: int, selector: str) -> None:
    piece = _find_piece(project_id, selector)
    if not piece:
        await message.answer("어느 조각을 쪼갤까요? 예: /split 1 또는 /split 결")
        return
    state = InterviewState(mode="awaiting_split", project_id=project_id, active_piece=piece["number"])
    interviews[message.from_user.id] = state
    await message.answer(
        f"{piece['title']}을 다시 4개 조각으로 나눌게요.\n\n"
        "직접 4줄로 써도 되고, '초안'이라고 보내면 제가 먼저 제안할게요.\n"
        "중간에 마음이 바뀌면 '바꾸자'라고 말해도 됩니다."
    )


async def _handle_split_answer(message: Message, state: InterviewState) -> None:
    project_id = state.project_id
    if not project_id:
        await _ask_for_project(message)
        return
    text = message.text.strip()
    piece = _find_piece(project_id, state.active_piece)
    if not piece:
        interviews[message.from_user.id] = InterviewState(mode="workspace", project_id=project_id)
        await message.answer("조각을 찾지 못했어요. /status 로 구조를 확인해 주세요.")
        return

    if _wants_change(text):
        state.mode = "awaiting_revision"
        await message.answer(f"좋아요. {piece['title']}을 어떤 방향으로 바꿀까요?")
        return

    if text in {"초안", "제안", "먼저 써줘"}:
        await message.answer(f"{piece['title']}의 4분할 초안을 만들고 있어요.")
        text = await story_ai.generate(
            message.from_user.id,
            project_id,
            (
                f"{piece['title']}을 4개의 하위 조각으로 나눠라. "
                "각 조각은 장면으로 보이는 행동 중심 문장이어야 한다. "
                "대사로 설명하지 말고 행동, 선택, 상황으로 드러내라. "
                "복선, 위기 심화, 캐릭터 일관성 경고를 포함하라."
            ),
        )
        for part in _chunk(text):
            await message.answer(part)

    child_bodies = _extract_four_parts(text)
    child_numbers = _child_numbers(piece["number"])
    for number, body in zip(child_numbers, child_bodies):
        title = f"{number}. {_short_title(body)}"
        db.add_section(project_id, "piece", title, body)

    db.add_section(project_id, "structure", f"{piece['number']} 4분할 원문", text)
    interviews[message.from_user.id] = InterviewState(
        mode="workspace",
        project_id=project_id,
        active_piece=child_numbers[0],
    )
    await message.answer(f"{piece['title']}을 {', '.join(child_numbers)}로 쪼갰어요.")
    await _send_next_menu(message, project_id, child_numbers[0])


async def _handle_revision_answer(message: Message, state: InterviewState) -> None:
    project_id = state.project_id
    if not project_id:
        await _ask_for_project(message)
        return
    piece = _find_piece(project_id, state.active_piece)
    if not piece:
        await message.answer("수정할 조각을 찾지 못했어요.")
        return
    request = message.text.strip()
    await message.answer(f"{piece['title']} 수정안을 만들고 있어요.")
    result = await story_ai.generate(
        message.from_user.id,
        project_id,
        (
            f"다음 조각을 사용자의 수정 요청에 맞게 다시 설계해라.\n\n"
            f"조각: {piece['title']}\n기존 내용:\n{piece['body']}\n\n"
            f"수정 요청:\n{request}\n\n"
            "수정 이유와 컨시스턴시 경고가 있으면 함께 적어라."
        ),
    )
    db.add_section(project_id, "revision", f"{piece['title']} 수정안", result)
    interviews[message.from_user.id] = InterviewState(
        mode="workspace",
        project_id=project_id,
        active_piece=piece["number"],
    )
    for part in _chunk(result):
        await message.answer(part)
    await _send_next_menu(message, project_id, piece["number"])


async def _ai_conversation(message: Message, project_id: int, task: str) -> None:
    await message.answer("좋아요. 방금 말한 의도를 설계에 어떻게 반영할지 먼저 잡아볼게요.")
    result = await story_ai.generate(
        message.from_user.id,
        project_id,
        (
            "작가가 방금 한 말을 시나리오 설계 지시로 해석해라.\n\n"
            f"작가의 말:\n{task}\n\n"
            "반드시 다음 형식으로 답하라.\n"
            "1. 반영 요약: 작가의 의도를 한두 문장으로 정리\n"
            "2. 영향받는 조각: 어느 번호나 파트에 반영할지 제안\n"
            "3. 장면화 제안: 설명 대사 없이 행동, 선택, 상황으로 보이게 제안\n"
            "4. 컨시스턴시 경고: 모순 위험이 있으면 표시, 없으면 생략\n"
            "5. 다음 질문: 지금 작가에게 물어봐야 할 가장 중요한 질문 1~2개\n\n"
            "작가가 순서를 지정했다면 그 순서를 존중하고, 멋대로 기승전결 순서로 되돌아가지 마라."
        ),
    )
    db.add_section(project_id, "conversation", task[:80], result)
    for part in _chunk(result):
        await message.answer(part)
    state = interviews.get(message.from_user.id)
    active = state.active_piece if state else ""
    await _send_next_menu(message, project_id, active)


async def _send_next_menu(message: Message, project_id: int, active_piece: str = "") -> None:
    active = _find_piece(project_id, active_piece) if active_piece else None
    active_line = f"지금은 {active['title']}을 보고 있어요." if active else "아직 보고 있는 조각은 없어요."
    await message.answer(
        f"{active_line}\n\n"
        "이제 이렇게 말하면 돼요.\n"
        "- 이 조각을 더 쪼개자\n"
        "- 결부터 잡자 / 전으로 가자 / 1.2로 가자\n"
        "- 이 장면을 더 위험하게 바꾸자\n"
        "- 전체 구조 보여줘\n"
        "- 다음에 뭘 물어봐야 할지 추천해줘\n\n"
        "숫자만 보내도 이해하지만, 그냥 말로 지시하는 편이 더 정확합니다."
    )


async def _recommend_next(message: Message, project_id: int) -> None:
    await _ai_conversation(
        message,
        project_id,
        "현재 설계에서 다음에 어느 번호 조각을 쪼개거나 수정하면 좋을지 3가지로 추천해줘.",
    )


def _current_project_id(message: Message) -> int | None:
    state = interviews.get(message.from_user.id)
    if state and state.project_id:
        return state.project_id
    return current_projects.get(message.from_user.id)


async def _ask_for_project(message: Message) -> None:
    await message.answer("먼저 /start 로 작품을 만들거나 /use 번호 로 프로젝트를 선택해 주세요.")


def _ensure_root_pieces(project_id: int) -> None:
    existing = {_parse_piece_title(row["title"])[0] for row in db.sections(project_id, ["piece"])}
    root_bodies = {
        "1": "기: 인물의 욕망, 결핍, 관계, 세계의 규칙을 행동으로 보여주는 구간.",
        "2": "승: 주인공이 벗어나려 할수록 더 큰 위기와 선택으로 들어가는 구간.",
        "3": "전: 관계와 복선이 뒤집히고, 주인공의 결핍이 가장 큰 대가를 만드는 구간.",
        "4": "결: 미리 심은 복선과 선택으로 결말의 감정을 회수하는 구간.",
    }
    for number, label in ROOT_PIECES:
        if number not in existing:
            db.add_section(project_id, "piece", f"{number}. {label}", root_bodies[number])


def _pieces(project_id: int) -> list[dict[str, str]]:
    items: dict[str, dict[str, str]] = {}
    for row in db.sections(project_id, ["piece"]):
        number, label = _parse_piece_title(row["title"])
        if number:
            items[number] = {
                "id": str(row["id"]),
                "number": number,
                "title": row["title"],
                "body": row["body"],
                "label": label,
            }
    return [items[key] for key in sorted(items, key=_number_key)]


def _find_piece(project_id: int, selector: str) -> dict[str, str] | None:
    selector = (selector or "").strip()
    if not selector:
        return None
    selector = _keyword_to_number(selector) or selector
    match = re.search(r"\d+(?:\.\d+)*", selector)
    wanted = match.group(0) if match else selector
    for piece in _pieces(project_id):
        if piece["number"] == wanted:
            return piece
    return None


def _structure_text(project_id: int) -> str:
    pieces = _pieces(project_id)
    if not pieces:
        return "아직 번호 조각이 없어요. /plan 으로 시작해 주세요."
    lines = ["현재 구조:"]
    for piece in pieces:
        indent = "  " * (piece["number"].count("."))
        first = piece["body"].splitlines()[0] if piece["body"] else ""
        lines.append(f"{indent}{piece['title']} - {first[:70]}")
    return "\n".join(lines)


def _parse_piece_title(title: str) -> tuple[str, str]:
    match = re.match(r"^(\d+(?:\.\d+)*)\.\s*(.*)", title)
    if not match:
        return "", title
    return match.group(1), match.group(2)


def _number_key(number: str) -> tuple[int, ...]:
    return tuple(int(part) for part in number.split(".") if part.isdigit())


def _child_numbers(parent: str) -> list[str]:
    return [f"{parent}.{index}" for index in range(1, 5)]


def _selector_from_text(text: str) -> str:
    match = re.search(r"\d+(?:\.\d+)*", text)
    if match:
        return match.group(0)
    return _keyword_to_number(text) or ""


def _menu_action(text: str) -> str | None:
    compact = text.strip().replace(".", "").replace("번", "")
    return {
        "1": "split",
        "①": "split",
        "2": "select",
        "②": "select",
        "3": "revise",
        "③": "revise",
        "4": "structure",
        "④": "structure",
        "5": "recommend",
        "⑤": "recommend",
    }.get(compact)


def _keyword_to_number(text: str) -> str:
    compact = text.replace(" ", "")
    if compact in {"기", "기부터", "기로", "기파트", "도입", "시작"}:
        return "1"
    if compact in {"승", "승부터", "승으로", "승파트", "전개"}:
        return "2"
    if compact in {"전", "전부터", "전으로", "전파트", "전환"}:
        return "3"
    if compact in {"결", "결부터", "결로", "결파트", "결말", "엔딩"}:
        return "4"
    return ""


def _wants_split(text: str) -> bool:
    return any(word in text for word in ["쪼개", "나눠", "분할", "split", "더 잘게", "4개"])


def _wants_change(text: str) -> bool:
    return any(word in text for word in ["바꾸", "수정", "고치", "다시", "아니야", "변경"])


def _wants_structure(text: str) -> bool:
    compact = text.replace(" ", "")
    return any(word in compact for word in ["전체구조", "구조보기", "상태", "번호보기", "목록"])


def _extract_four_parts(text: str) -> list[str]:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    parts: list[str] = []
    current: list[str] = []
    pattern = re.compile(r"^(?:\d+(?:\.\d+)*|[1-4])[\.\)]\s+")
    for line in lines:
        if pattern.match(line) and current:
            parts.append("\n".join(current).strip())
            current = [pattern.sub("", line).strip()]
        else:
            current.append(pattern.sub("", line).strip())
    if current:
        parts.append("\n".join(current).strip())

    if len(parts) < 4:
        parts = lines[:4]
    while len(parts) < 4:
        parts.append("미정: 다음 인터뷰에서 구체화할 조각.")
    return parts[:4]


def _short_title(body: str) -> str:
    first = body.replace("\n", " ").strip()
    if not first:
        return "미정"
    first = re.sub(r"^[\-*\d\.\)\s]+", "", first)
    return first[:36]


def _chunk(text: str, limit: int = 3500) -> list[str]:
    chunks = []
    remaining = text
    while len(remaining) > limit:
        cut = remaining.rfind("\n", 0, limit)
        if cut < 1:
            cut = limit
        chunks.append(remaining[:cut].strip())
        remaining = remaining[cut:].strip()
    if remaining:
        chunks.append(remaining)
    return chunks


async def main() -> None:
    global db, story_ai
    config = load_config()
    db = Database(config.database_path)
    story_ai = StoryAI(config.openai_api_key, config.openai_model, db)
    bot = Bot(config.telegram_bot_token)
    dp = Dispatcher()
    dp.include_router(router)
    logger.info("Story Architect bot is starting polling.")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
