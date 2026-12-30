FROM alpine:3.22
RUN apk add --no-cache bash ca-certificates curl vim diffutils coreutils ncurses-terminfo-base \
    && adduser -D -u 10001 student
COPY --chmod=755 kubectl /usr/local/bin/kubectl
ENV HOME=/home/student TERM=xterm-256color EDITOR=vi
USER 10001
WORKDIR /home/student
CMD ["sleep","infinity"]
