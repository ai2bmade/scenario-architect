FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY story_architect ./story_architect

RUN mkdir -p /app/data

CMD ["python", "-m", "story_architect"]

