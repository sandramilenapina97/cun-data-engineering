FROM python:3.12-slim AS extractor
RUN pip install --no-cache-dir requests
WORKDIR /app
COPY src/extract.py src/fixture.py ./
ENV DATA=/data SECRET=/secrets
USER 50000:0
CMD ["python","-u","extract.py"]

FROM apache/airflow:2.10.5-python3.11 AS airflow
RUN pip install --no-cache-dir "apache-airflow==2.10.5" docker "psycopg[binary]>=3.2" google-auth-oauthlib
COPY src/ /opt/airflow/src/
ENV PYTHONPATH=/opt/airflow/src DATA=/data SECRET=/secrets
