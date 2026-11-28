FROM python:3.13-alpine
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOST=0.0.0.0 PORT=8080 DATA_DIR=/app/data
RUN addgroup -S door && adduser -S -G door door && mkdir -p /app/data && chown door:door /app/data
COPY app.py .
COPY static ./static
ARG DEFAULT_FLAG=CTF{the_door_knows_its_name}
ENV IMAGE_FLAG=${DEFAULT_FLAG}
USER door
EXPOSE 8080
CMD ["python", "app.py"]
