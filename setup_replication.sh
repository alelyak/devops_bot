#!/bin/bash
echo "Настройка репликации..."
sleep 10
docker exec postgres-master psql -U postgres -c "SELECT pg_create_physical_replication_slot('replica_slot');" 2>/dev/null
docker exec postgres-slave pg_ctl -D /var/lib/postgresql/data stop 2>/dev/null
docker exec postgres-slave rm -rf /var/lib/postgresql/data/*
docker exec postgres-slave bash -c "PGPASSWORD=postgres pg_basebackup -h db -D /var/lib/postgresql/data -U postgres -P -R"
docker restart postgres-slave
echo "Репликация настроена!"
