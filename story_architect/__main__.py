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

BEATS_PER_ACT = 20

ACT_SLOT_LABELS = {
    "1": [
        "오프닝 이미지",
        "일상 세계",
        "주인공의 겉 욕망",
        "결핍이 행동으로 드러나는 순간",
        "핵심 관계의 첫 마찰",
        "방해 세력의 그림자",
        "사건의 작은 씨앗",
        "거절 또는 회피",
        "작은 선택",
        "선택의 첫 대가",
        "복선이 될 물건/약속",
        "조력자 또는 반대자의 등장",
        "공적 압박",
        "사적 상처",
        "가짜 탈출구",
        "문이 닫히는 순간",
        "첫 계획",
        "첫 계획의 균열",
        "막 전환 선택",
        "돌아갈 수 없는 진입",
    ],
    "2": [
        "새 규칙 적응",
        "첫 작은 성공",
        "성공의 비용",
        "관계의 오해",
        "빌런의 압박 강화",
        "복선의 두 번째 노출",
        "주인공의 잘못된 전략",
        "위기에서 더 깊은 위기",
        "동맹의 조건",
        "내적 결핍의 반복",
        "공개적 실패",
        "사적 고립",
        "예상 밖 도움",
        "더 큰 선택",
        "선택의 부작용",
        "관계 균열",
        "중간 반전",
        "새 목표",
        "숨겨진 진실의 힌트",
        "승에서 전으로 넘어가는 덫",
    ],
    "3": [
        "판이 뒤집히는 사건",
        "믿음의 붕괴",
        "빌런의 우위",
        "주인공의 최악 선택",
        "관계 단절",
        "복선의 의미 변화",
        "숨겨진 상처 폭발",
        "도망칠수록 좁아지는 길",
        "조력자의 한계",
        "잘못된 승리",
        "가장 큰 손실",
        "진실의 조각",
        "주인공의 자기 인식",
        "대가를 감수하는 선택",
        "마지막 계획의 씨앗",
        "계획 준비",
        "빌런과 정면 충돌 직전",
        "돌아온 복선",
        "결정적 희생 또는 포기",
        "결로 넘어가는 마지막 문",
    ],
    "4": [
        "최종 국면 진입",
        "마지막 장애물",
        "주인공의 변화가 행동으로 드러남",
        "빌런의 마지막 유혹/공격",
        "관계의 회복 또는 결별",
        "복선 회수 1",
        "복선 회수 2",
        "예상 밖 해결 장치",
        "최종 선택",
        "선택의 즉각적 결과",
        "숨겨진 감정의 표면화",
        "빌런의 결말",
        "조력자/주변 인물의 결산",
        "주제의 행동적 증명",
        "감정의 정점",
        "후폭풍",
        "새로운 균형",
        "오프닝과 대응되는 이미지",
        "관객에게 남길 질문",
        "엔딩 이미지",
    ],
}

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

평소에는 명령어 없이 그냥 말하면 됩니다. 예: 오프닝 장면 이어 써줘, 방금 장면을 더 차갑게 바꿔줘.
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
    await message.answer(
        f"현재 프로젝트: #{project_id} {project['title']}\n\n"
        "이제 그냥 대화하듯이 이어가면 돼요."
    )


@router.message(Command("plan"))
async def plan(message: Message) -> None:
    if not allowed(message):
        return
    project_id = _current_project_id(message)
    if not project_id:
        await _ask_for_project(message)
        return
    _ensure_story_grid(project_id)
    interviews[message.from_user.id] = InterviewState(mode="workspace", project_id=project_id, active_piece="1.1")
    await message.answer(
        "기/승/전/결을 각각 20개 장면 슬롯으로 깔았어요. 이제 원하는 장면부터 말로 집어가며 같이 쓰면 됩니다."
    )


@router.message(Command("status"))
async def status(message: Message) -> None:
    if not allowed(message):
        return
    project_id = _current_project_id(message)
    if not project_id:
        await _ask_for_project(message)
        return
    _ensure_story_grid(project_id)
    await _send_structure(message, project_id)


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

    _ensure_story_grid(project_id)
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

    _ensure_story_grid(project_id)
    interviews[user_id] = InterviewState(mode="workspace", project_id=project_id, active_piece="1.1")
    await message.answer(
        f"프로젝트를 만들었어요. #{project_id} {state.data['title']}\n\n"
        "기/승/전/결을 각각 20개 장면 슬롯으로 깔았어요. 이제 챗봇처럼 같이 쓰면 됩니다."
    )


async def _handle_workspace_text(message: Message, state: InterviewState, project_id: int) -> None:
    text = message.text.strip()
    normalized = text.replace(" ", "")
    action = _menu_action(text)

    if action == "split":
        if state.active_piece:
            await _start_split(message, project_id, state.active_piece)
        else:
            await message.answer("어느 부분부터 쪼갤까요? 예: 결부터, 오프닝부터, 관계 균열부터")
        return

    if action == "select":
        await message.answer("어느 부분으로 갈까요? 예: 결부터, 전으로 가자, 오프닝으로 가자")
        return

    if action == "revise":
        piece = _find_piece(project_id, state.active_piece) if state.active_piece else None
        if not piece:
            await message.answer("어느 부분을 바꿀까요? 예: 오프닝 수정, 결말 수정")
            return
        state.mode = "awaiting_revision"
        await message.answer(f"{_public_piece_title(piece)}을 어떻게 바꿀까요? 바꾸고 싶은 방향을 그대로 말해주세요.")
        return

    if action == "structure":
        await _send_structure(message, project_id)
        return

    if action == "recommend":
        await _recommend_next(message, project_id)
        return

    if _wants_structure(text):
        await _send_structure(message, project_id)
        return

    if _wants_change(text):
        piece = _find_piece(project_id, state.active_piece) if state.active_piece else None
        if not piece:
            await message.answer("어느 부분을 바꿀까요? 예: 오프닝 수정, 결말 수정")
            return
        state.mode = "awaiting_revision"
        await message.answer(f"{_public_piece_title(piece)}을 어떻게 바꿀까요? 바꾸고 싶은 방향을 그대로 말해주세요.")
        return

    if "추천" in normalized:
        await _recommend_next(message, project_id)
        return

    if _wants_scene_draft(text):
        mentioned_piece = _piece_mentioned_in_text(project_id, text)
        selector = _selector_from_text(text) or (mentioned_piece["number"] if mentioned_piece else state.active_piece)
        await _write_scene_draft(message, project_id, selector, text)
        return

    if _wants_continue_draft(text) and state.active_piece:
        await _write_scene_draft(message, project_id, state.active_piece, text)
        return

    if "부터" in normalized:
        selector = _selector_from_text(text)
        piece = _find_piece(project_id, selector) or _piece_mentioned_in_text(project_id, text)
        if piece:
            state.active_piece = piece["number"]
            await message.answer(f"좋아요. {_public_piece_title(piece)}부터 잡아볼게요. 계속 말해 주세요.")
            return

    if _wants_split(text):
        mentioned_piece = _piece_mentioned_in_text(project_id, text)
        selector = _selector_from_text(text) or (mentioned_piece["number"] if mentioned_piece else state.active_piece)
        await _start_split(message, project_id, selector)
        return

    piece = _find_piece(project_id, _selector_from_text(text)) or _piece_mentioned_in_text(project_id, text)
    if piece:
        state.active_piece = piece["number"]
        await message.answer(f"{_public_piece_title(piece)}을 선택했어요. 이 부분을 어떻게 다듬을까요?")
        return

    await _ai_conversation(message, project_id, text)


async def _write_scene_draft(message: Message, project_id: int, selector: str, request: str) -> None:
    piece = _find_piece(project_id, selector)
    if not piece:
        await message.answer("어느 장면을 쓸까요? 예: 오프닝 장면 써줘, 지금 장면 대사까지 써줘")
        return

    if "." not in piece["number"]:
        await message.answer(
            f"{_public_piece_title(piece)}은 큰 막이에요. 그 안의 어떤 장면부터 쓸지 말로 골라 주세요. 예: 오프닝 장면, 첫 실패 장면, 관계 균열 장면"
        )
        return

    interviews[message.from_user.id] = InterviewState(
        mode="workspace",
        project_id=project_id,
        active_piece=piece["number"],
    )
    result = await story_ai.generate(
        message.from_user.id,
        project_id,
        (
            "아래 내부 장면 슬롯을 실제 시나리오 원고 초안으로 작성해라. 설계 조언이나 질문으로 끝내지 말고, "
            "작가가 바로 복사해 고칠 수 있는 장면 본문을 써라.\n\n"
            f"내부 장면 위치: {piece['title']}\n"
            f"사용자에게 보일 장면 이름: {_public_piece_title(piece)}\n"
            f"현재 설계 내용:\n{piece['body']}\n\n"
            f"작가의 추가 지시:\n{request}\n\n"
            "작성 규칙:\n"
            "- 내부 번호를 본문이나 설명에 쓰지 않는다.\n"
            "- 한국 시나리오 문체로 쓴다.\n"
            "- 장면 제목, 지문, 행동, 짧은 대사를 포함한다.\n"
            "- 인물의 성격과 감정은 설명하지 말고 행동과 선택으로 보여준다.\n"
            "- 대사는 과하게 설명하지 않고 서브텍스트를 둔다.\n"
            "- 극단적인 상징, 기적, 저주, 천사/악마식 대비보다 생활감 있는 작은 사건과 미묘한 감정 변화를 우선한다.\n"
            "- 제3자에게는 사소해 보이지만 인물에게는 크게 남는 일을 장면의 엔진으로 쓴다.\n"
            "- 장면 끝에는 다음 장면으로 넘어가고 싶게 만드는 변화나 압박을 둔다.\n"
            "- 정보가 부족해도 멈추지 말고 합리적인 초안을 쓴 뒤, 마지막에 '작가 확인 질문' 1~2개만 붙인다."
        ),
    )
    db.add_section(project_id, "draft", f"{piece['title']} 장면 원고", result)
    for part in _chunk(result):
        await message.answer(part)


async def _start_split(message: Message, project_id: int, selector: str) -> None:
    piece = _find_piece(project_id, selector)
    if not piece:
        await message.answer("어느 부분을 쪼갤까요? 예: 오프닝, 관계 균열, 결말")
        return
    state = InterviewState(mode="awaiting_split", project_id=project_id, active_piece=piece["number"])
    interviews[message.from_user.id] = state
    await message.answer(
        f"{_public_piece_title(piece)}을 다시 4개 조각으로 나눌게요.\n\n"
        "기/승/전/결 같은 큰 막은 이미 여러 장면 슬롯이 있으니, 보통은 특정 장면 하나를 더 쪼개면 좋아요.\n"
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
        await message.answer(f"좋아요. {_public_piece_title(piece)}을 어떤 방향으로 바꿀까요?")
        return

    if text in {"초안", "제안", "먼저 써줘"}:
        text = await story_ai.generate(
            message.from_user.id,
            project_id,
            (
                f"{_public_piece_title(piece)}을 4개의 하위 조각으로 나눠라. "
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
    await message.answer(
        f"{_public_piece_title(piece)}을 더 작은 조각들로 쪼갰어요. 이제 원하는 부분을 말로 골라 바로 이어갈 수 있어요."
    )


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
    result = await story_ai.generate(
        message.from_user.id,
        project_id,
        (
            f"다음 내부 조각을 사용자의 수정 요청에 맞게 다시 설계해라.\n\n"
            f"내부 조각: {piece['title']}\n사용자에게 보일 이름: {_public_piece_title(piece)}\n기존 내용:\n{piece['body']}\n\n"
            f"수정 요청:\n{request}\n\n"
            "수정 이유와 컨시스턴시 경고가 있으면 함께 적어라. 내부 번호는 사용자에게 쓰지 마라."
        ),
    )
    db.update_section_body(int(piece["id"]), result)
    db.add_section(project_id, "revision", f"{piece['title']} 수정 기록", result)
    interviews[message.from_user.id] = InterviewState(
        mode="workspace",
        project_id=project_id,
        active_piece=piece["number"],
    )
    for part in _chunk(result):
        await message.answer(part)


async def _ai_conversation(message: Message, project_id: int, task: str) -> None:
    state = interviews.get(message.from_user.id)
    active_piece = _find_piece(project_id, state.active_piece) if state and state.active_piece else None
    active_note = ""
    if active_piece and _references_active_piece(task):
        active_note = (
            f"현재 작업 위치: {_public_piece_title(active_piece)}\n"
            f"현재 조각 내용:\n{active_piece['body']}\n\n"
        )
    macro_note = (
        "사용자와는 챗봇처럼 자연스럽게 대화한다. 매번 사용법 메뉴를 붙이지 말고, 지금 요청에 직접 답한다.\n"
        "사용자가 장면을 써달라고 하거나 '계속', '이어 써', '방금 것 더'처럼 말하면 실제 원고를 쓴다. 설계 설명만 하고 멈추지 않는다.\n"
        "'만들고 있어요', '수정안을 만들고 있어요' 같은 상태 알림 문장으로 시작하지 않는다.\n"
        "답변 뒤에 번호 메뉴나 사용법 안내를 붙이지 않는다.\n"
        "현재 작업 위치는 사용자가 '이 장면', '여기', '계속', 특정 장면처럼 분명히 참조할 때만 사용한다. 일반적인 구조 지시를 특정 오프닝 장면으로 끌고 가지 않는다.\n"
        "내부 번호는 사용자에게 노출하지 않는다. 장면은 '기 - 오프닝 이미지'처럼 자연어 이름으로 부른다.\n"
        "중요: 기/승/전/결은 단일 장면이 아니라 각각 20개 안팎의 장면 슬롯으로 이루어진 큰 막이다.\n"
        "'기 써줘'는 기 전체의 여러 장면 슬롯을 설계하거나 수정하라는 뜻으로 해석하고, 한 장면처럼 쓰지 마라.\n"
        "'기승전결 요약', '큰 구조', '전체 흐름' 요청은 4개 장면으로 쓰지 말고, 각 막의 20개 슬롯 또는 큰 덩어리별 흐름으로 답한다.\n"
        "개별 장면은 내부적으로만 슬롯으로 다룬다. 먼저 큰 슬롯을 잡고, 필요할 때 그 슬롯을 4개로 더 쪼갠다.\n\n"
        "톤: 극단적인 선악, 기적, 저주, 천사/악마 같은 상징 대비를 피하고 현실적인 작은 사건과 생활감 있는 갈등을 우선한다.\n\n"
    )
    result = await story_ai.generate(
        message.from_user.id,
        project_id,
        (
            macro_note +
            active_note +
            "작가가 방금 한 말을 시나리오 설계 지시로 해석해라.\n\n"
            f"작가의 말:\n{task}\n\n"
            "답변 방식:\n"
            "- 사용자의 말에 직접 답한다.\n"
            "- 필요하면 영향받는 조각, 장면화 제안, 컨시스턴시 경고를 자연스럽게 섞는다.\n"
            "- 매번 번호 목록으로 길게 쓰지 않는다.\n"
            "- 사용법 메뉴를 붙이지 않는다.\n"
            "- 내부 번호를 쓰지 않는다.\n"
            "- 사용자가 숫자 하나만 말했다고 해서 자동으로 기/승/전/결 중 하나로 이동했다고 단정하지 않는다.\n"
            "- 마지막에는 다음에 같이 정할 질문 1개만 짧게 붙인다.\n\n"
            "작가가 순서를 지정했다면 그 순서를 존중하고, 멋대로 기승전결 순서로 되돌아가지 마라."
        ),
    )
    db.add_section(project_id, "conversation", task[:80], result)
    for part in _chunk(result):
        await message.answer(part)


async def _send_next_menu(message: Message, project_id: int, active_piece: str = "") -> None:
    active = _find_piece(project_id, active_piece) if active_piece else None
    active_line = f"지금은 {_public_piece_title(active)}을 보고 있어요." if active else "아직 보고 있는 조각은 없어요."
    await message.answer(
        f"{active_line}\n\n"
        "이제 이렇게 말하면 돼요.\n"
        "- 이 장면을 실제 원고로 써줘\n"
        "- 오프닝 장면을 대사까지 써줘\n"
        "- 이 조각을 더 쪼개자\n"
        "- 결부터 잡자 / 전으로 가자 / 오프닝으로 가자\n"
        "- 이 장면을 더 위험하게 바꾸자\n"
        "- 전체 구조 보여줘\n"
        "- 다음에 뭘 물어봐야 할지 추천해줘\n\n"
        "숫자만 보내도 이해하지만, 그냥 말로 지시하는 편이 더 정확합니다."
    )


async def _send_structure(message: Message, project_id: int) -> None:
    for part in _chunk(_structure_text(project_id)):
        await message.answer(part)


async def _recommend_next(message: Message, project_id: int) -> None:
    await _ai_conversation(
        message,
        project_id,
        "현재 설계에서 다음에 어느 장면 덩어리를 쪼개거나 수정하면 좋을지 3가지로 추천해줘. 내부 번호는 쓰지 말고 자연어 장면 이름으로 말해줘.",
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
        "1": "기: 여러 장면 슬롯으로 이루어진 큰 막. 인물의 욕망, 결핍, 관계, 세계의 규칙을 행동으로 보여준다.",
        "2": "승: 여러 장면 슬롯으로 이루어진 큰 막. 벗어나려 할수록 더 큰 위기와 선택으로 들어간다.",
        "3": "전: 여러 장면 슬롯으로 이루어진 큰 막. 관계와 복선이 뒤집히고 결핍의 대가가 커진다.",
        "4": "결: 여러 장면 슬롯으로 이루어진 큰 막. 미리 심은 복선과 선택으로 결말의 감정을 회수한다.",
    }
    for number, label in ROOT_PIECES:
        if number not in existing:
            db.add_section(project_id, "piece", f"{number}. {label}", root_bodies[number])


def _ensure_story_grid(project_id: int) -> None:
    _ensure_root_pieces(project_id)
    existing = {_parse_piece_title(row["title"])[0] for row in db.sections(project_id, ["piece"])}
    act_labels = dict(ROOT_PIECES)
    for act_number, labels in ACT_SLOT_LABELS.items():
        act_label = act_labels[act_number]
        for index, label in enumerate(labels, start=1):
            number = f"{act_number}.{index}"
            if number not in existing:
                db.add_section(project_id, "piece", f"{number}. {label}", _slot_body(act_label, index, label))


def _slot_body(act_label: str, index: int, label: str) -> str:
    return (
        f"{act_label}의 {index}번째 장면 슬롯: {label}.\n"
        "아직 확정 장면이 아니라 설계 칸입니다. 인물의 행동, 선택, 상황, 복선, 위기 심화를 인터뷰로 채워 넣으세요."
    )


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


def _piece_mentioned_in_text(project_id: int, text: str) -> dict[str, str] | None:
    compact = text.replace(" ", "")
    if "기승전결" in compact:
        return None
    candidates = []
    for piece in _pieces(project_id):
        label = piece["label"].replace(" ", "")
        if len(label) >= 2 and label in compact:
            candidates.append(piece)
    if not candidates:
        return None
    return sorted(candidates, key=lambda piece: (piece["number"].count("."), len(piece["label"])), reverse=True)[0]


def _structure_text(project_id: int) -> str:
    pieces = _pieces(project_id)
    if not pieces:
        return "아직 구조가 없어요. /plan 으로 시작해 주세요."
    lines = ["현재 구조 (기/승/전/결, 각 20개 장면 슬롯):"]
    for piece in pieces:
        indent = "  " * (piece["number"].count("."))
        first = piece["body"].splitlines()[0] if piece["body"] else ""
        lines.append(f"{indent}{_public_piece_title(piece)} - {first[:70]}")
    return "\n".join(lines)


def _parse_piece_title(title: str) -> tuple[str, str]:
    match = re.match(r"^(\d+(?:\.\d+)*)\.\s*(.*)", title)
    if not match:
        return "", title
    return match.group(1), match.group(2)


def _public_piece_title(piece: dict[str, str]) -> str:
    number = piece.get("number", "")
    label = piece.get("label", "") or piece.get("title", "")
    act_labels = dict(ROOT_PIECES)
    if "." not in number:
        return label
    act = act_labels.get(number.split(".")[0], "")
    return f"{act} - {label}" if act else label


def _number_key(number: str) -> tuple[int, ...]:
    return tuple(int(part) for part in number.split(".") if part.isdigit())


def _child_numbers(parent: str) -> list[str]:
    return [f"{parent}.{index}" for index in range(1, 5)]


def _selector_from_text(text: str) -> str:
    stripped = text.strip()
    if stripped.isdigit():
        return ""
    match = re.search(r"\d+\.\d+(?:\.\d+)*", text)
    if match:
        return match.group(0)
    act_match = re.search(r"([1-4])\s*(?:막|파트|부)\b", text)
    if act_match:
        return act_match.group(1)
    return _keyword_to_number(text) or ""


def _menu_action(text: str) -> str | None:
    compact = text.strip().replace(".", "").replace("번", "")
    return {
        "①": "split",
        "②": "select",
        "③": "revise",
        "④": "structure",
        "⑤": "recommend",
    }.get(compact)


def _keyword_to_number(text: str) -> str:
    compact = text.replace(" ", "")
    if compact in {"기", "기부터", "기로", "기파트", "기막", "1막", "도입", "시작"}:
        return "1"
    if compact in {"승", "승부터", "승으로", "승파트", "승막", "2막", "전개"}:
        return "2"
    if compact in {"전", "전부터", "전으로", "전파트", "전막", "3막", "전환"}:
        return "3"
    if compact in {"결", "결부터", "결로", "결파트", "결막", "4막", "결말", "엔딩"}:
        return "4"
    return ""


def _wants_split(text: str) -> bool:
    return any(word in text for word in ["쪼개", "나눠", "분할", "split", "더 잘게", "4개"])


def _wants_change(text: str) -> bool:
    return any(word in text for word in ["바꾸", "수정", "고치", "아니야", "변경"])


def _wants_scene_draft(text: str) -> bool:
    compact = text.replace(" ", "").lower()
    write_words = ["써", "작성", "집필", "원고", "초고", "초안", "대사", "이어"]
    scene_words = ["장면", "씬", "scene", "이부분", "이조각", "이걸", "여기", "지금", "이어서", "계속"]
    if any(word in compact for word in ["전체구조", "구조보기", "쪼개", "나눠", "분할"]):
        return False
    return any(word in compact for word in write_words) and (
        any(word in compact for word in scene_words) or bool(re.search(r"\d+(?:\.\d+)+", compact))
    )


def _wants_continue_draft(text: str) -> bool:
    compact = text.replace(" ", "").lower()
    return compact in {
        "계속",
        "계속써",
        "이어써",
        "이어서",
        "더써",
        "좋아계속",
        "방금거계속",
        "방금것계속",
    } or any(word in compact for word in ["방금장면", "방금씬", "이전장면"])


def _references_active_piece(text: str) -> bool:
    compact = text.replace(" ", "").lower()
    if re.search(r"\d+\.\d+(?:\.\d+)*", compact):
        return True
    return any(
        word in compact
        for word in [
            "이장면",
            "이씬",
            "이조각",
            "이부분",
            "여기",
            "방금",
            "계속",
            "이어",
            "대사",
            "원고",
        ]
    )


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
