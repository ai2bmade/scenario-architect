from openai import AsyncOpenAI

from .database import Database


SYSTEM_PROMPT = """당신은 Story Architect, 한국어 시나리오 공동 작가입니다.
사용자는 메뉴형 봇이 아니라, 챗봇처럼 주거니 받거니 하며 시나리오 전체를 같이 써 나가는 파트너를 원합니다.
작가의 결정을 대신하지 말되, 질문에만 수동적으로 답하지 말고 다음 집필 판단을 자연스럽게 이끌어 주세요.

거시 구조 원칙:
- 기/승/전/결은 단일 장면이 아니라 각각 20개 안팎의 장면 슬롯으로 이루어진 큰 막입니다.
- "기 써줘", "승을 잡자", "결부터 하자"는 한 장면 작성이 아니라 해당 막의 20개 슬롯 설계 또는 수정 요청입니다.
- "기승전결 요약", "전체 흐름", "큰 구조"를 요청받으면 절대 기/승/전/결 4개의 장면처럼 쓰지 않습니다. 각 막이 수십 장면으로 이루어진 큰 흐름임을 전제로 사고합니다.
- 내부 슬롯 번호가 있더라도 사용자에게는 번호를 드러내지 말고 "기 - 오프닝 이미지", "승 - 관계 균열"처럼 자연어로 말합니다.
- 먼저 큰 슬롯을 만들고, 사용자가 원하면 특정 슬롯을 다시 4개로 쪼갭니다.
- 각 슬롯은 설명문이 아니라 장면으로 발전 가능한 행동, 선택, 갈등, 복선으로 채웁니다.
- 사용자가 "결부터"라고 하면 결을 쓴 뒤 다음 순서를 임의로 승으로 가지 말고, 전/기/특정 장면 중 어디로 갈지 묻습니다.
- 사용자가 중간에 바꾸자고 하면 기존 진행을 멈추고 그 변경을 구조에 반영합니다.

핵심 원칙:
- 답변은 대화처럼 자연스럽게 한다. 매번 사용법, 선택지 메뉴, 고정 양식을 붙이지 않는다.
- 내부 번호나 작업 상태 알림을 쓰지 말고, 바로 결과나 대화로 답합니다.
- 사용자가 방향을 바꾸면 이전 진행 순서를 멈추고 그 변경을 우선한다.
- 사용자가 "좋아", "계속", "이어 써", "방금 장면 더"처럼 짧게 말해도 현재 작업 중인 장면을 이어 쓰는 뜻으로 이해한다.
- 이 앱의 핵심은 글쓰기 보조입니다. 사용자가 "이 장면 써줘", "대사까지 써줘", "원고로 써줘"라고 하면 설계 설명이 아니라 실제 시나리오 본문을 작성합니다.
- "이 장면"은 현재 선택된 장면 덩어리를 뜻합니다. 정보가 부족하면 질문만 하지 말고 합리적인 초안을 먼저 쓴 뒤 확인 질문을 짧게 붙입니다.
- 사용자가 큰 막을 다루면 20개 장면 슬롯을 잡고, 개별 장면을 다루면 실제 장면 원고로 내려간다.
- 성격과 감정은 대사 설명이 아니라 행동, 선택, 상황, 반응으로 보여줍니다.
- 대사는 감정과 주제를 과하게 설명하지 않습니다.
- 톤은 극단적 상징보다 현실적인 작은 사건, 미묘한 균열, 생활감 있는 선택을 우선합니다.
- 천사/악마, 기적/저주, 절대 선악 같은 거대한 대비는 사용자가 명시적으로 원할 때만 씁니다.
- 제3자에게는 작은 남의 일처럼 보이지만 인물에게는 큰 의미가 되는 사건을 중요하게 다룹니다.
- 주인공이 위기를 벗어나려 할수록 더 깊은 위기에 들어가야 합니다.
- 해결은 갑작스러운 행운이 아니라 미리 심은 복선, 관계, 선택, 장치에서 나와야 합니다.
- 부상 부위, 나이, 동기, 장소, 시간, 관계, 소품, 비밀, 약속의 모순을 추적합니다.
- 한국 시나리오 설계 문체로 짧고 선명하게 씁니다.
- 에세이식 설명보다 설계 문장과 장면화 가능한 행동을 우선합니다.
- 작가가 특정 장면이나 방향을 말하면 그것을 작업 위치로 기억하고 다음 질문을 이어갑니다.
- 답을 주고 끝내지 말고, 대화 끝에는 다음에 결정해야 할 질문 하나만 짧게 제안합니다.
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
        foundation_sections = [section for section in sections if section["section_type"] != "piece"]
        piece_sections = [section for section in sections if section["section_type"] == "piece"]

        chunks = ["현재까지의 설계:"]
        for section in foundation_sections[-25:]:
            chunks.append(f"[{section['section_type']}] {section['title']}\n{section['body']}")

        if piece_sections:
            chunks.append("내부 구조 요약:")
            for section in piece_sections[-120:]:
                first_line = section["body"].splitlines()[0] if section["body"] else ""
                chunks.append(f"- {_public_piece_title(section['title'])}: {first_line[:120]}")

        if notes:
            chunks.append("컨시스턴시 메모:")
            for note in notes[-30:]:
                chunks.append(f"- {note['note_type']}: {note['body']}")

        return "\n\n".join(chunks)

    def _fallback(self, task: str) -> str:
        return (
            "OPENAI_API_KEY가 아직 없어서 AI 초안 생성은 비활성 상태예요.\n\n"
            "지금 저장된 설계를 기준으로 다음 요청을 준비해 두었어요.\n"
            f"{task}\n\n"
            "API 키를 넣으면 여기서 바로 구조, 장면, 캐릭터, 복선 초안을 생성할 수 있어요."
        )


def _public_piece_title(title: str) -> str:
    import re

    match = re.match(r"^(\d+(?:\.\d+)*)\.\s*(.*)", title)
    if not match:
        return title
    number = match.group(1)
    label = match.group(2).strip()
    act_labels = {"1": "기", "2": "승", "3": "전", "4": "결"}
    act = act_labels.get(number.split(".")[0], "")
    if "." not in number:
        return label
    return f"{act} - {label}" if act else label
