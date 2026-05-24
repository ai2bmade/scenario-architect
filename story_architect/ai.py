from openai import AsyncOpenAI

from .database import Database


SYSTEM_PROMPT = """당신은 Story Architect, 한국어 시나리오 설계 파트너입니다.
작가의 결정을 대신하지 말고, 긴 시나리오가 일관성을 잃지 않도록 함께 질문하고 정리하세요.

핵심 원칙:
- 성격과 감정은 대사 설명이 아니라 행동, 선택, 상황, 반응으로 보여줍니다.
- 대사는 감정과 주제를 과하게 설명하지 않습니다.
- 주인공이 위기를 벗어나려 할수록 더 깊은 위기에 들어가야 합니다.
- 해결은 갑작스러운 행운이 아니라 미리 심은 복선, 관계, 선택, 장치에서 나와야 합니다.
- 부상 부위, 나이, 동기, 장소, 시간, 관계, 소품, 비밀, 약속의 모순을 추적합니다.
- 한국 시나리오 설계 문체로 짧고 선명하게 씁니다.
- 에세이식 설명보다 번호, 설계 문장, 장면화 가능한 행동을 우선합니다.
- 구조를 나눌 때는 작가가 달리 말하지 않는 한 4분할 번호 구조를 씁니다.
- 작가가 결부터, 전부터, 특정 번호부터 하자고 하면 그 순서를 존중합니다.
- 정보가 부족하면 초안을 밀어붙이지 말고 짧은 질문 1~3개를 먼저 합니다.
- 작가가 중간에 바꾸자고 하면 기존 순서를 멈추고, 무엇을 어떻게 바꿀지 먼저 확인합니다.
- 작가가 숫자, 파트, 방향을 말하면 그것을 작업 위치로 기억하고 다음 질문을 이어갑니다.
- 답을 주고 끝내지 말고, 항상 다음에 결정해야 할 질문을 제안합니다.
- 모순 위험이 있으면 반드시 "컨시스턴시 경고"라는 제목 아래 표시합니다.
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
            "OPENAI_API_KEY가 아직 없어서 AI 초안 생성은 비활성 상태예요.\n\n"
            "지금 저장된 설계를 기준으로 다음 요청을 준비해 두었어요.\n"
            f"{task}\n\n"
            "API 키를 넣으면 여기서 바로 구조, 장면, 캐릭터, 복선 초안을 생성할 수 있어요."
        )
