-- Migration du 31/12/2026 : versions d'un même flash (réécriture du brouillon avec les retours du pilote).
-- À exécuter UNE fois dans le SQL Editor du projet Supabase de veille-ftt, si sql/schema.sql a été exécuté avant cette date.
alter table flash_editions add column if not exists version int not null default 1;
alter table flash_editions add column if not exists version_de bigint references flash_editions (id) on delete set null;
drop index if exists flash_editions_numero_normal;
create unique index if not exists flash_editions_numero_version_normal on flash_editions (numero, version) where mode = 'normal';
