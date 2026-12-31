-- Schéma Supabase de l'agent Flash veille RDI
-- À exécuter une fois dans le SQL Editor du projet Supabase de veille-ftt (les tables sont préfixées flash_).
-- Toutes les tables sont protégées par RLS sans aucune politique : seule la clé secrète
-- (sb_secret_…), rangée dans les secrets GitHub et Streamlit, peut lire et écrire.

-- Paramètres modifiables depuis l'app : chaque enregistrement crée une version, rien n'est écrasé
create table if not exists flash_parametres (
  version      bigint generated always as identity primary key,
  contenu      jsonb not null,
  commentaire  text,
  cree_le      timestamptz not null default now()
);

create table if not exists flash_editions (
  id                   bigint generated always as identity primary key,
  numero               int not null,
  version              int not null default 1,        -- 2, 3… : brouillon réécrit avec les retours du pilote
  version_de           bigint references flash_editions (id) on delete set null,
  mode                 text not null default 'normal' check (mode in ('normal', 'test')),
  theme                text not null,
  theme_code           text not null,
  parametres_version   bigint references flash_parametres (version) on delete set null,
  periode_debut        date not null,
  periode_fin          date not null,
  envoi_prevu          date not null,
  statut               text not null default 'brouillon' check (statut in ('brouillon', 'envoye_lecteurs', 'abandonne')),
  diffusion            text not null default 'Interne',
  a_la_une             jsonb,
  a_venir              jsonb not null default '[]',
  problemes            jsonb not null default '[]',
  usage                jsonb not null default '{}',
  cout_estime          numeric(8, 3),
  nom_fichier          text,
  note_globale         smallint check (note_globale between 1 and 5),
  commentaire          text,
  votes_oui            int check (votes_oui >= 0),
  votes_non            int check (votes_non >= 0),
  envoye_le            date,
  cree_le              timestamptz not null default now()
);
create unique index if not exists flash_editions_numero_version_normal on flash_editions (numero, version) where mode = 'normal';

create table if not exists flash_signaux (
  id               bigint generated always as identity primary key,
  edition_id       bigint not null references flash_editions (id) on delete cascade,
  theme_code       text not null,
  retenu           boolean not null,           -- false : candidat écarté par la rédaction
  rang             int,
  niveau           text,
  titre            text not null,
  texte            text,
  etiquette        text,
  domaine          text,
  horizon          text,
  programme_code   text,
  programme        text,
  action           jsonb,
  sources          jsonb not null default '[]',
  a_la_une         boolean not null default false,
  publie           boolean,                    -- renseigné par le pilote : gardé dans la version envoyée ?
  relu_par         text,                       -- expert qui a relu un « À agir »
  cree_le          timestamptz not null default now()
);
create index if not exists flash_signaux_edition on flash_signaux (edition_id);

create table if not exists flash_retours (
  id                 bigint generated always as identity primary key,
  signal_id          bigint not null unique references flash_signaux (id) on delete cascade,
  verdict            text not null check (verdict in ('utile', 'pas_utile', 'aurait_du_figurer')),
  niveau_corrige     text check (niveau_corrige in ('À agir', 'À surveiller', 'Pour info')),
  programme_corrige  text,
  action_pertinente  boolean,
  commentaire        text,
  cree_le            timestamptz not null default now(),
  maj_le             timestamptz not null default now()
);

create table if not exists flash_sources_avis (
  domaine      text primary key,
  avis         text not null check (avis in ('privilegier', 'fiable', 'exclure')),
  commentaire  text,
  maj_le       timestamptz not null default now()
);

-- portee : 'tous' (tous thèmes) ou le code d'un thème ('A', 'B', 'C'…)
create table if not exists flash_consignes (
  id        bigint generated always as identity primary key,
  texte     text not null,
  portee    text not null default 'tous',
  active    boolean not null default true,
  cree_le   timestamptz not null default now()
);

create table if not exists flash_lecons (
  id             bigint generated always as identity primary key,
  texte          text not null,
  justification  text,
  portee         text not null default 'tous',
  statut         text not null default 'proposee' check (statut in ('proposee', 'validee', 'rejetee')),
  retours_vus    int not null default 0,
  cree_le        timestamptz not null default now(),
  decide_le      timestamptz
);

create table if not exists flash_executions (
  id           bigint generated always as identity primary key,
  debut        timestamptz not null default now(),
  fin          timestamptz,
  mode         text not null,
  statut       text not null default 'en_cours' check (statut in ('en_cours', 'ok', 'sans_flash', 'echec')),
  message      text,
  edition_id   bigint references flash_editions (id) on delete set null,
  cout_estime  numeric(8, 3)
);

alter table flash_parametres    enable row level security;
alter table flash_editions      enable row level security;
alter table flash_signaux       enable row level security;
alter table flash_retours       enable row level security;
alter table flash_sources_avis  enable row level security;
alter table flash_consignes     enable row level security;
alter table flash_lecons        enable row level security;
alter table flash_executions    enable row level security;
