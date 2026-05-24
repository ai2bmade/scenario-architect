import asyncio
import logging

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


HELP = """Story Architect

/new 제목 | 한 줄 이야기
/projects
/use 프로젝트번호
/overview 전체 줄거리나 기획의도 저장
/character 캐릭터 설계 저장
/structure 기승전결/플로우/씬 구조 저장
/foreshadow 복선/회수 장치 저장
/note 컨시스턴시 경고 저장
/ask 요청 내용
/export 현재 프로젝트 전체 보기
"""


def allowed(message: Message) -> bool:
    config = load_config()
    return not config.allowed_telegram_ids or message.from_user.id in config.allowed_telegram_ids


def current_key(user_id: int) -> str:
    return f"current_project:{user_id}"


current_projects: dict[str, int] = {}


@router.message(Command("start", "help"))
async def start(message: Message) -> None:
    if not allowed(message):
        await message.answer("허용된 사용자만 사용할 수 있어.")
        return
    await message.answer(HELP)


@router.message(Command("new"))
async def new_project(message: Message) -> None:
    if not allowed(message):
        return
    text = message.text.removeprefix("/new").strip()
    if "|" not in text:
        await message.answer("형식: /new 제목 | 한 줄 이야기")
        return
    title, premise = [part.strip() for part in text.split("|", 1)]
    project_id = db.create_project(message.from_user.id, title, premise)
    current_projects[current_key(message.from_user.id)] = project_id
    db.add_section(project_id, "overview", "한 줄 이야기", premise)
    await message.answer(f"프로젝트 생성 완료: #{project_id} {title}")


@router.message(Command("projects"))
async def projects(message: Message) -> None:
    if not allowed(message):
        return
    rows = db.list_projects(message.from_user.id)
    if not rows:
        await message.answer("아직 프로젝트가 없어. /new 로 시작해.")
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
        await message.answer("프로젝트를 찾지 못했어.")
        return
    current_projects[current_key(message.from_user.id)] = project_id
    await message.answer(f"현재 프로젝트: #{project_id} {project['title']}")


@router.message(Command("overview", "character", "structure", "foreshadow", "note"))
async def save_section(message: Message) -> None:
    if not allowed(message):
        return
    project_id = _current_project_id(message)
    if not project_id:
        await message.answer("먼저 /new 또는 /use 로 프로젝트를 선택해.")
        return
    command = message.text.split(maxsplit=1)[0].removeprefix("/")
    body = message.text.split(maxsplit=1)[1].strip() if len(message.text.split(maxsplit=1)) > 1 else ""
    if not body:
        await message.answer(f"형식: /{command} 내용")
        return
    if command == "note":
        db.add_consistency_note(project_id, "manual", body)
        await message.answer("컨시스턴시 메모 저장 완료.")
        return
    db.add_section(project_id, command, command, body)
    await message.answer(f"{command} 저장 완료.")


@router.message(Command("ask"))
async def ask(message: Message) -> None:
    if not allowed(message):
        return
    project_id = _current_project_id(message)
    if not project_id:
        await message.answer("먼저 /new 또는 /use 로 프로젝트를 선택해.")
        return
    task = message.text.removeprefix("/ask").strip()
    if not task:
        await message.answer("형식: /ask 요청 내용")
        return
    await message.answer("초안 작성 중...")
    result = await story_ai.generate(message.from_user.id, project_id, task)
    db.add_section(project_id, "ai_draft", task[:80], result)
    await message.answer(_chunk(result)[0])
    for part in _chunk(result)[1:]:
        await message.answer(part)


@router.message(Command("export"))
async def export(message: Message) -> None:
    if not allowed(message):
        return
    project_id = _current_project_id(message)
    if not project_id:
        await message.answer("먼저 /new 또는 /use 로 프로젝트를 선택해.")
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
        body.append("## Consistency Notes")
        for note in notes:
            body.append(f"- {note['body']}")
    text = "\n".join(body)
    for part in _chunk(text):
        await message.answer(part)


@router.message(F.text)
async def free_text(message: Message) -> None:
    if not allowed(message):
        return
    await message.answer("명령어로 저장해줘.\n\n" + HELP)


def _current_project_id(message: Message) -> int | None:
    return current_projects.get(current_key(message.from_user.id))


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

