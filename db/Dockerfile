FROM postgres:17
COPY init.sql /docker-entrypoint-initdb.d/
RUN echo "wal_level = replica" >> /usr/share/postgresql/postgresql.conf.sample && \
    echo "max_wal_senders = 3" >> /usr/share/postgresql/postgresql.conf.sample && \
    echo "log_replication_commands = on" >> /usr/share/postgresql/postgresql.conf.sample && \
    echo "logging_collector = on" >> /usr/share/postgresql/postgresql.conf.sample && \
    echo "log_directory = '/var/log/postgresql'" >> /usr/share/postgresql/postgresql.conf.sample && \
    echo "log_filename = 'postgresql.log'" >> /usr/share/postgresql/postgresql.conf.sample
EXPOSE 5432
