from openai import AsyncOpenAI

from .database import Database


SYSTEM_PROMPT = """You are Story Architect, a Korean screenplay design partner.
Your job is not to overwrite the writer, but to maintain consistency while expanding a long-form scenario.

Core rules:
- Do not explain personality through dialogue; reveal it through action, choice, behavior, and situation.
- Do not make dialogue over-explain emotion or theme.
- A protagonist escaping danger should usually enter a deeper danger.
- Resolution must come from foreshadowed devices, relationships, or choices, not sudden luck.
- Track contradictions in body injury, age, motivation, location, time, relationships, props, secrets, and promises.
- Write in Korean screenplay planning language, concise but vivid.
- Prefer design bullets and sceneable actions over essay-like explanation.
- When splitting structure, use 4-part nested design unless the writer asks otherwise.
- If you find a continuity risk, mark it under "컨시스턴시 경고".
"""


class StoryAI:
    def __init__(self, api_key: str | None, model: str, db: Database) -> None:
        self.api_key = api_key
        self.model = model
        self.db = db
        self.client = AsyncOpenAI(api_key=api_key) if api_key else None

    async def generate(self, owner_id: int, project_id: int, task: str) -> str:
        project = self.db.get_project(project_id, owner_id)
        if not project:
            return "프로젝트를 찾지 못했어요."
        context = self._context(project_id)
        if not self.client:
            return self._fallback(task)
        response = await self.client.responses.create(
            model=self.model,
            instructions=SYSTEM_PROMPT,
            input=f"{context}\n\n요청:\n{task}",
        )
        return response.output_text.strip()

    def _context(self, project_id: int) -> str:
        sections = self.db.sections(project_id)
        notes = self.db.notes(project_id)
        chunks = ["현재까지의 설계:"]
        for section in sections[-30:]:
            chunks.append(f"[{section['section_type']}] {section['title']}\n{section['body']}")
        if notes:
            chunks.append("컨시스턴시 메모:")
            for note in notes[-20:]:
                chunks.append(f"- {note['note_type']}: {note['body']}")
        return "\n\n".join(chunks)

    def _fallback(self, task: str) -> str:
        return (
            "OPENAI_API_KEY가 아직 없어 초안 생성은 비활성 상태예요.\n\n"
            "지금 저장된 설계를 기준으로 다음 요청을 준비했어요.\n"
            f"{task}\n\n"
            "API 키를 넣으면 여기서 바로 구조, 캐릭터, 복선 초안을 생성할 수 있어요."
        )
