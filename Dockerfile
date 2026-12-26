FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -m twiggy && mkdir /store && chown twiggy /store
COPY *.py group.js index.html ./
COPY data ./data
USER twiggy
ENV TWIGGY_DB=/store/twiggy.sqlite PORT=8000
CMD ["sh","-c","exec uvicorn main:app --host 0.0.0.0 --port ${PORT}"]
