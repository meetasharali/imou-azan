FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg tzdata && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY imou_azan ./imou_azan
ENV IMOU_AZAN_DATA=/data
VOLUME /data
EXPOSE 8080
CMD ["python", "-m", "imou_azan"]
