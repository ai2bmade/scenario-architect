import asyncio
import logging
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
    path: list[str] = field(default_factory=list)
    current_topic: str = ""


current_projects: dict[int, int] = {}
interviews: dict[int, InterviewState] = {}


HELP = """Story Architect

/start - 새 작품 인터뷰 시작
/projects - 저장된 프로젝트 목록
/use 번호 - 기존 프로젝트 선택
/plan - 선택한 프로젝트의 기승전결 분해 시작
/ask 요청 - 현재 프로젝트를 바탕으로 AI에게 설계 요청
/export - 현재 프로젝트 전체 복사용 보기
"""


FOUNDATION_STEPS = [
    ("title", "어떤 글을 쓰고 싶으신가요? 먼저 가제목을 주세요."),
    ("genre_tone", "장르와 톤은 어떻게 잡을까요? 예: 로맨틱 코미디, 미스터리 멜로, 시대극, 블랙코미디."),
    ("premise", "한 줄 이야기로 말하면 어떤 작품인가요?"),
    ("intent", "기획의도는 무엇인가요? 관객이 무엇을 느끼거나 생각하길 바라나요?"),
    ("references", "참고하고 싶은 영화, 드라마, 소설, 실제 사건을 3~4개 적어주세요."),
    ("protagonist_want", "주인공은 무엇을 가장 원하나요? 겉으로 원하는 것과 속으로 원하는 것이 다르면 둘 다 적어주세요."),
    ("protagonist_flaw", "주인공의 결핍, 약점, 반복해서 저지르는 실수는 무엇인가요?"),
    ("main_relationship", "상대역 또는 가장 중요한 관계는 누구이며, 두 사람은 왜 끌리고 왜 충돌하나요?"),
    ("villain", "빌런 또는 방해 세력은 누구인가요? 그 사람도 자기 입장에서는 무엇을 원하나요?"),
    ("supporting_characters", "다른 주요 출연 캐릭터들을 적어주세요. 이름이 없어도 역할만 써도 됩니다."),
    ("ending_emotion", "마지막에 관객에게 남기고 싶은 감정은 무엇인가요? 웃음, 먹먹함, 통쾌함, 불안, 해방감 같은 식으로요."),
    ("foreshadowing", "반드시 심고 싶은 복선, 물건, 약속, 비밀, 상처, 장소가 있나요?"),
    ("avoid_cliche", "피하고 싶은 클리셰나 절대 하지 말아야 할 표현 방식이 있나요?"),
]


PLAN_CHOICES = {
    "1": ("기승전결", ["기", "승", "전", "결"]),
    "2": ("결승전기", ["결", "승", "전", "기"]),
    "3": ("자유", []),
}


def allowed(message: Message) -> bool:
    config = load_config()
    user = message.from_user
    return bool(user) and (not config.allowed_telegram_ids or user.id in config.allowed_telegram_ids)


@router.message(Command("start"))
async def start(message: Message) -> None:
    if not allowed(message):
        await message.answer("허용된 사용자만 사용할 수 있어요.")
        return
    user_id = message.from_user.id
    interviews[user_id] = InterviewState(mode="foundation")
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
    await message.answer(f"현재 프로젝트: #{project_id} {project['title']}\n\n이제 /plan 또는 /ask 로 이어갈 수 있어요.")


@router.message(Command("plan"))
async def plan(message: Message) -> None:
    if not allowed(message):
        return
    project_id = current_projects.get(message.from_user.id)
    if not project_id:
        await message.answer("먼저 /start 로 작품을 만들거나 /use 로 프로젝트를 선택해 주세요.")
        return
    interviews[message.from_user.id] = InterviewState(mode="plan_choice", project_id=project_id)
    await message.answer(
        "기승전결을 어떻게 나눌까요?\n\n"
        "1. 기 → 승 → 전 → 결 순서로 설계\n"
        "2. 결말부터 정하고 거꾸로 설계\n"
        "3. 직접 순서를 입력\n\n"
        "번호나 원하는 순서를 적어주세요."
    )


@router.message(Command("ask"))
async def ask(message: Message) -> None:
    if not allowed(message):
        return
    project_id = current_projects.get(message.from_user.id)
    if not project_id:
        await message.answer("먼저 /start 로 작품을 만들거나 /use 로 프로젝트를 선택해 주세요.")
        return
    task = message.text.removeprefix("/ask").strip()
    if not task:
        await message.answer("형식: /ask 요청 내용")
        return
    await message.answer("초안을 설계하고 있어요.")
    result = await story_ai.generate(message.from_user.id, project_id, task)
    db.add_section(project_id, "ai_draft", task[:80], result)
    for part in _chunk(result):
        await message.answer(part)


@router.message(Command("export"))
async def export(message: Message) -> None:
    if not allowed(message):
        return
    project_id = current_projects.get(message.from_user.id)
    if not project_id:
        await message.answer("먼저 /start 로 작품을 만들거나 /use 로 프로젝트를 선택해 주세요.")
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
            body.append(f"- {note['body']}")
    for part in _chunk("\n".join(body)):
        await message.answer(part)


@router.message(F.text)
async def free_text(message: Message) -> None:
    if not allowed(message):
        return
    user_id = message.from_user.id
    state = interviews.get(user_id)
    if not state:
        await message.answer("작품을 시작하려면 /start 를 눌러주세요.")
        return
    if state.mode == "foundation":
        await _handle_foundation_answer(message, state)
    elif state.mode == "plan_choice":
        await _handle_plan_choice(message, state)
    elif state.mode == "plan_split":
        await _handle_plan_split(message, state)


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
    for section_type, title in [
        ("foundation", "장르와 톤"),
        ("character", "주인공의 욕망"),
        ("character", "주인공의 결핍"),
        ("relationship", "메인 관계"),
        ("villain", "방해 세력"),
        ("character", "다른 주요 출연 캐릭터"),
        ("ending", "결말의 감정"),
        ("foreshadowing", "반드시 심을 복선"),
        ("guardrail", "피할 클리셰"),
    ]:
        value = _section_value(section_type, title, state.data)
        if value:
            db.add_section(project_id, section_type, title, value)
    interviews.pop(user_id, None)

    await message.answer(
        f"프로젝트를 만들었어요. #{project_id} {state.data['title']}\n\n"
        "이제 전체 설계를 쪼개겠습니다. /plan 을 보내주세요."
    )


def _section_value(section_type: str, title: str, data: dict[str, str]) -> str:
    mapping = {
        "장르와 톤": "genre_tone",
        "주인공의 욕망": "protagonist_want",
        "주인공의 결핍": "protagonist_flaw",
        "메인 관계": "main_relationship",
        "방해 세력": "villain",
        "다른 주요 출연 캐릭터": "supporting_characters",
        "결말의 감정": "ending_emotion",
        "반드시 심을 복선": "foreshadowing",
        "피할 클리셰": "avoid_cliche",
    }
    return data.get(mapping.get(title, ""), "")


async def _handle_plan_choice(message: Message, state: InterviewState) -> None:
    text = message.text.strip()
    label, order = PLAN_CHOICES.get(text, ("직접 입력", [part.strip() for part in text.replace("→", ",").split(",") if part.strip()]))
    if not order:
        await message.answer("원하는 순서를 쉼표로 적어주세요. 예: 결, 기, 승, 전")
        return
    state.mode = "plan_split"
    state.path = order
    state.step_index = 0
    state.current_topic = order[0]
    await message.answer(
        f"{label} 순서로 갈게요.\n\n"
        f"먼저 '{state.current_topic}'을 4개의 흐름으로 나누면 어떻게 나눌까요?\n"
        "직접 써도 되고, '초안'이라고 쓰면 제가 먼저 제안합니다."
    )


async def _handle_plan_split(message: Message, state: InterviewState) -> None:
    text = message.text.strip()
    user_id = message.from_user.id
    project_id = state.project_id
    if not project_id:
        await message.answer("프로젝트 연결이 끊겼어요. /plan 으로 다시 시작해 주세요.")
        return

    topic = state.current_topic
    if text == "초안":
        await message.answer(f"'{topic}'의 4분할 초안을 만들고 있어요.")
        result = await story_ai.generate(
            user_id,
            project_id,
            f"'{topic}'을 4개의 흐름으로 나누어라. 각 흐름은 장면으로 보일 수 있는 행동 중심 문장으로 쓰고, 복선과 위기 심화를 포함하라.",
        )
        db.add_section(project_id, "structure", f"{topic} 4분할 초안", result)
        for part in _chunk(result):
            await message.answer(part)
    else:
        db.add_section(project_id, "structure", f"{topic} 4분할", text)
        await message.answer(f"'{topic}' 4분할을 저장했어요.")

    state.step_index += 1
    if state.step_index >= len(state.path):
        interviews.pop(user_id, None)
        await message.answer(
            "큰 뼈대 1차 분해가 끝났어요.\n\n"
            "다음에는 /ask 로 특정 흐름을 더 쪼개거나, /export 로 지금까지 설계를 복사할 수 있어요."
        )
        return

    state.current_topic = state.path[state.step_index]
    await message.answer(
        f"다음은 '{state.current_topic}'입니다.\n"
        "이 파트를 4개의 흐름으로 나누면 어떻게 나눌까요? 직접 쓰거나 '초안'이라고 보내주세요."
    )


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
