FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATA_DIR=/data
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --system --uid 10001 --no-create-home archive && install -d -o archive -g archive -m 0700 /data
COPY archive ./archive
COPY start.sh .
USER archive
EXPOSE 5001
CMD ["sh", "/srv/start.sh"]
