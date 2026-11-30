# VERSION 0.2
# AUTHOR:           Nicholas Long <nicholas.long@nlr.gov>
# DESCRIPTION:      Dockerfile for running BuildingSync Website with Python 3.12 (Alpine 3.23 system Python)
# TO_BUILD_AND_RUN: docker-compose build && docker-compose up
FROM alpine:3.23

RUN apk add --no-cache python3 \
        python3-dev \
        postgresql-dev \
        alpine-sdk \
        pcre \
        pcre-dev \
        libxslt-dev \
        linux-headers \
        bash \
        bash-completion \
        git \
        nginx && \
    ln -sf /usr/bin/python3 /usr/bin/python && \
    rm -f /usr/lib/python3*/EXTERNALLY-MANAGED && \
    python -m ensurepip && \
    rm -r /usr/lib/python*/ensurepip && \
    ln -sf /usr/bin/pip3 /usr/bin/pip && \
    pip install --upgrade pip setuptools && \
    pip install supervisor==4.3.0 && \
    mkdir -p /var/log/supervisord/ && \
    rm -r /root/.cache && \
    addgroup -g 1000 uwsgi && \
    adduser -G uwsgi -H -u 1000 -S uwsgi && \
    mkdir -p /run/nginx && \
    rm -f /etc/nginx/conf.d/default.conf && \
    echo "gem: --no-rdoc --no-ri" > /etc/gemrc

## Note on some of the commands above:
##   - create the uwsgi user and group to have id of 1000
##   - copy over python3 as python
##   - remove the PEP 668 EXTERNALLY-MANAGED marker (Alpine 3.19+) so pip can install
##     into the system Python; this image runs only this app, so there is no apk-managed
##     Python package for pip to conflict with
##   - pip install --upgrade pip overwrites the pip so it is no longer a symlink
##   - install supervisor that works with Python3. Use >= 4.3.0, which loads its
##     entry points via importlib on Python >= 3.8; 4.2.x imports pkg_resources,
##     which setuptools (upgraded above) no longer ships.

WORKDIR /srv/buildingsync-website
COPY /requirements.txt /srv/buildingsync-website/requirements.txt
RUN pip install -r requirements.txt

WORKDIR /srv/buildingsync-website
### Copy over the remaining part of the application and some helpers
COPY . /srv/buildingsync-website/

### Copy the wait-for-it command to /usr/local
COPY /docker/wait-for-it.sh /usr/local/wait-for-it.sh

# nginx configurations - replace the main nginx.conf with our custom configuration
COPY /docker/nginx.conf /etc/nginx/nginx.conf
# Supervisor looks in /etc/supervisor for the configuration file.
COPY /docker/supervisord.conf /etc/supervisor/supervisord.conf

# entrypoint sets some permissions on directories that may be shared volumes
COPY /docker/buildingsync-website-entrypoint.sh /usr/local/bin/buildingsync-website-entrypoint
RUN chmod 775 /usr/local/bin/buildingsync-website-entrypoint
ENTRYPOINT ["buildingsync-website-entrypoint"]

CMD ["supervisord"]

EXPOSE 80
