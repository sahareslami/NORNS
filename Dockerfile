FROM python:3.10-slim

WORKDIR /norns

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Arguments given to `docker run` are passed to reproduce.sh, e.g. `-s full`.
# With no arguments the one-corpus evaluation (Corpus C) runs.
ENTRYPOINT [ "bash", "reproduce.sh" ]
