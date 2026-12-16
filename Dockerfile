# == Build Front End
FROM node:current-alpine AS web_builder
RUN apk add --no-cache git
RUN mkdir /statics

WORKDIR /front/

COPY front/ /front/

ARG SONARI_FOLDER
ARG NEXT_PUBLIC_APP_VERSION
# Set as ENV so it's available when next.config.js runs
ENV NEXT_PUBLIC_APP_VERSION=$NEXT_PUBLIC_APP_VERSION
RUN echo NEXT_PUBLIC_SONARI_FOLDER=$SONARI_FOLDER > /front/.env.local
RUN echo NEXT_TELEMETRY_DISABLED=1 >> /front/.env.local

RUN npm install
RUN npx update-browserslist-db@latest --yes

RUN npm run build

# == Build the Python environment
# Compilers and -dev packages stay in this stage; the runtime image only gets
# the finished virtualenv (sonari#161).
FROM python:3.13-alpine AS python_builder

RUN apk add --no-cache \
    build-base \
    python3-dev \
    libffi-dev \
    libsndfile-dev

RUN python -m venv /venv
ENV PATH="/venv/bin:$PATH"

# Install the Python dependencies
COPY /back/requirements.txt /build/requirements.txt
RUN pip install --no-cache-dir -r /build/requirements.txt

# Install Sonari, with the frontend statics in the package
WORKDIR /build
COPY /back/src /build/src
COPY /back/pyproject.toml /build/pyproject.toml
COPY /back/README.md /build/README.md
COPY /back/LICENSE /build/LICENSE
COPY --from=web_builder /front/out/ /build/src/sonari/statics/
RUN pip install --no-cache-dir --no-deps .

# == Run the web server
FROM python:3.13-alpine

# Security fixes arrive before the next base image; only runtime libraries.
# curl is used by the compose healthcheck.
RUN apk upgrade --no-cache && apk add --no-cache \
    libsndfile \
    libffi \
    libstdc++ \
    curl \
    # soundfile loads "libsndfile.so"; without the -dev package only the .so.1 exists.
    && ln -s "$(basename "$(ls /usr/lib/libsndfile.so.1* | head -1)")" /usr/lib/libsndfile.so

COPY --from=python_builder /venv /venv
ENV PATH="/venv/bin:$PATH"

WORKDIR /code

COPY /back/src /code/src
COPY /back/app.py /code/app.py
COPY /back/pyproject.toml /code/pyproject.toml
COPY /back/alembic.ini /code/alembic.ini
COPY /back/README.md /code/README.md
COPY /back/LICENSE /code/LICENSE

# pip is not needed at runtime; its vendored packages are old (sonari#161).
RUN /venv/bin/python -m pip uninstall -y pip \
    && /usr/local/bin/python -m pip uninstall -y pip

# Create a directory for audio files
RUN mkdir /audio
RUN mkdir /data

VOLUME ["/data"]

# Set the environment variables for the audio directory and the database URL
ENV SONARI_AUDIO_DIR="/audio"
ENV SONARI_DB_URL="sqlite+aiosqlite:////data/sonari.db"
ENV SONARI_DEV="false"
ENV SONARI_HOST="0.0.0.0"
ENV SONARI_PORT="5000"
ENV SONARI_LOG_LEVEL="info"
ENV SONARI_LOG_TO_STDOUT="true"
ENV SONARI_LOG_TO_FILE="false"
ENV SONARI_OPEN_ON_STARTUP="false"
ENV SONARI_DOMAIN="localhost"
# Optional: SONARI_APP_TOKEN_<SUFFIX>=snr.<uuid>.<secret> provisions integration users at startup (see sonari.system.env_app_users).
# Optional: SONARI_AUDIO_URL_SECRET signs the audio stream URLs; unset, a secret stored in the database is used (sonari#148).

# Expose the port for the web server
EXPOSE 5000

# Run the command to start the web server
CMD ["python", "app.py"]
