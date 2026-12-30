CREATE TABLE team (
	id VARCHAR(16) NOT NULL, 
	name TEXT NOT NULL, 
	owner_id VARCHAR(16) NOT NULL, 
	created_at BIGINT, 
	events INTEGER NOT NULL, 
	last_hash VARCHAR(64), 
	PRIMARY KEY (id)
);

CREATE TABLE person (
	team_id VARCHAR(16) NOT NULL, 
	id VARCHAR(16) NOT NULL, 
	name TEXT NOT NULL, 
	key_hash VARCHAR(64), 
	pin_hash TEXT, 
	pin_tries INTEGER NOT NULL, 
	pin_locked_until BIGINT, 
	joined_at BIGINT, 
	left_at BIGINT, 
	PRIMARY KEY (id), 
	UNIQUE (key_hash)
);

CREATE INDEX ix_person_team_id ON person (team_id);

CREATE TABLE invite (
	team_id VARCHAR(16) NOT NULL, 
	id VARCHAR(16) NOT NULL, 
	token_hash VARCHAR(64) NOT NULL, 
	name TEXT NOT NULL, 
	person_id VARCHAR(16), 
	expires_at BIGINT NOT NULL, 
	used_at BIGINT, 
	PRIMARY KEY (id), 
	UNIQUE (token_hash)
);

CREATE INDEX ix_invite_team_id ON invite (team_id);

CREATE TABLE session (
	team_id VARCHAR(16) NOT NULL, 
	token_hash VARCHAR(64) NOT NULL, 
	person_id VARCHAR(16) NOT NULL, 
	expires_at BIGINT NOT NULL, 
	pin_at BIGINT, 
	PRIMARY KEY (token_hash)
);

CREATE INDEX ix_session_team_id ON session (team_id);

CREATE TABLE agent (
	team_id VARCHAR(16) NOT NULL, 
	id VARCHAR(16) NOT NULL, 
	owner_id VARCHAR(16) NOT NULL, 
	name TEXT NOT NULL, 
	tool VARCHAR(20) NOT NULL, 
	key_hash VARCHAR(64) NOT NULL, 
	may_share BOOLEAN NOT NULL, 
	connected_at BIGINT, 
	stopped_at BIGINT, 
	created_at BIGINT, 
	PRIMARY KEY (id), 
	UNIQUE (key_hash)
);

CREATE INDEX ix_agent_team_id ON agent (team_id);

CREATE TABLE card (
	team_id VARCHAR(16) NOT NULL, 
	id VARCHAR(16) NOT NULL, 
	owner_id VARCHAR(16) NOT NULL, 
	agent_id VARCHAR(16), 
	type VARCHAR(10) NOT NULL, 
	subject TEXT NOT NULL, 
	subject_key TEXT NOT NULL, 
	value TEXT NOT NULL, 
	value_key TEXT NOT NULL, 
	text TEXT NOT NULL, 
	reason TEXT NOT NULL, 
	proof TEXT NOT NULL, 
	source TEXT NOT NULL, 
	salt VARCHAR(32) NOT NULL, 
	search TEXT NOT NULL, 
	version VARCHAR(16) NOT NULL, 
	status VARCHAR(12) NOT NULL, 
	in_force BOOLEAN NOT NULL, 
	agreed_by VARCHAR(16), 
	agreed_at BIGINT, 
	created_at BIGINT, 
	shared_at BIGINT, 
	changed_at BIGINT, 
	PRIMARY KEY (id)
);

CREATE INDEX card_subject ON card (team_id, subject_key);

CREATE INDEX ix_card_team_id ON card (team_id);

CREATE TABLE link (
	team_id VARCHAR(16) NOT NULL, 
	id VARCHAR(16) NOT NULL, 
	from_kind VARCHAR(4) NOT NULL, 
	from_id VARCHAR(16) NOT NULL, 
	to_card VARCHAR(16) NOT NULL, 
	kind VARCHAR(12) NOT NULL, 
	confirmed BOOLEAN NOT NULL, 
	PRIMARY KEY (id)
);

CREATE INDEX ix_link_team_id ON link (team_id);

CREATE INDEX ix_link_from_id ON link (from_id);

CREATE INDEX ix_link_to_card ON link (to_card);

CREATE TABLE work (
	team_id VARCHAR(16) NOT NULL, 
	id VARCHAR(16) NOT NULL, 
	agent_id VARCHAR(16) NOT NULL, 
	text TEXT NOT NULL, 
	salt VARCHAR(32) NOT NULL, 
	state VARCHAR(10) NOT NULL, 
	created_at BIGINT, 
	changed_at BIGINT, 
	PRIMARY KEY (id)
);

CREATE INDEX ix_work_team_id ON work (team_id);

CREATE INDEX ix_work_agent_id ON work (agent_id);

CREATE TABLE objection (
	team_id VARCHAR(16) NOT NULL, 
	id VARCHAR(16) NOT NULL, 
	card_id VARCHAR(16) NOT NULL, 
	person_id VARCHAR(16) NOT NULL, 
	reason TEXT NOT NULL, 
	created_at BIGINT, 
	settled_at BIGINT, 
	PRIMARY KEY (id)
);

CREATE INDEX ix_objection_team_id ON objection (team_id);

CREATE INDEX ix_objection_card_id ON objection (card_id);

CREATE TABLE event (
	team_id VARCHAR(16) NOT NULL, 
	seq INTEGER NOT NULL, 
	id VARCHAR(16) NOT NULL, 
	kind VARCHAR(24) NOT NULL, 
	actor_kind VARCHAR(8) NOT NULL, 
	actor_id VARCHAR(16) NOT NULL, 
	card_id VARCHAR(16), 
	other_id VARCHAR(16), 
	work_id VARCHAR(16), 
	person_id VARCHAR(16), 
	agent_id VARCHAR(16), 
	detail VARCHAR(16), 
	only_for VARCHAR(16), 
	at BIGINT NOT NULL, 
	item_hash VARCHAR(64), 
	prev_hash VARCHAR(64) NOT NULL, 
	hash VARCHAR(64) NOT NULL, 
	PRIMARY KEY (id)
);

CREATE INDEX event_actor ON event (team_id, actor_id, seq);

CREATE INDEX ix_event_team_id ON event (team_id);

CREATE UNIQUE INDEX event_order ON event (team_id, seq);

CREATE INDEX ix_event_card_id ON event (card_id);

CREATE TABLE request_key (
	team_id VARCHAR(16) NOT NULL, 
	actor_id VARCHAR(16) NOT NULL, 
	"key" VARCHAR(64) NOT NULL, 
	action VARCHAR(40) NOT NULL, 
	body VARCHAR(64) NOT NULL, 
	result_id VARCHAR(16), 
	at BIGINT NOT NULL, 
	PRIMARY KEY (actor_id, "key")
);

CREATE INDEX ix_request_key_team_id ON request_key (team_id);
