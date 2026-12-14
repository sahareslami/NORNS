FROM python:3.10-slim

WORKDIR /norns

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# A writable matplotlib cache for containers run with --user.
ENV MPLCONFIGDIR=/tmp/matplotlib

# Arguments given to `docker run` are passed to reproduce.sh, e.g.
# `-s one-corpus`. With no arguments the full evaluation runs.
ENTRYPOINT [ "bash", "reproduce.sh" ]
