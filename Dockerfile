FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY engine engine
COPY server server
COPY web web
RUN useradd --create-home app && mkdir /data && chown app /data
USER app
# A host's proxy sits in front, so read the visitor's address from its header. It is used only for daily limits.
ENV DATA_DIR=/data PORT=8000 FORWARDED_ALLOW_IPS=*
EXPOSE 8000
CMD ["sh", "-c", "exec python -m uvicorn app:app --app-dir server --host 0.0.0.0 --port $PORT"]
