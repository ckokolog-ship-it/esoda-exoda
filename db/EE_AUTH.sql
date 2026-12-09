-- EE_AUTH.sql -- who may use the book, and their sessions (the package EE_AUTH).
--
-- The users are those of the bank: the password is asked of the bank (bk-api, /api/auth/login), never kept here.
-- This book only says who of them may come in, and what each may do:
--   VIEW   reads: the book, the reports
--   EDIT   and writes: entries (new, corrected, cancelled), partners
--   ADMIN  and the categories, the months (closed, opened again), the users of the book
-- A session: a random token given to the page (ee-api makes it); here only its SHA-256, never the token itself.
-- Errors EE-12x.

create table if not exists ee_user (
  username    varchar2(30)   constraint ee_user_pk primary key
                             constraint ee_user_name_ck check (username = lower(username)),
  full_name   varchar2(100),
  role        varchar2(5)    not null constraint ee_user_role_ck check (role in ('VIEW', 'EDIT', 'ADMIN')),
  active      varchar2(1)    default 'Y' not null constraint ee_user_active_ck check (active in ('Y', 'N')),
  last_login  date
);

create table if not exists ee_session (
  token_hash  varchar2(64)   constraint ee_session_pk primary key,
  username    varchar2(30)   not null constraint ee_session_user_fk references ee_user,
  client      varchar2(60),
  created_at  date           default sysdate not null,
  expires_at  date           not null
);
create index if not exists ee_session_user_ix on ee_session (username);

create or replace package ee_auth as
  -- hours a session lasts after its last use
  c_hours constant number := 12;

  -- a user of the bank allowed in, with a role (or changed; active N: out, his sessions closed)
  procedure set_user(p_username varchar2, p_full_name varchar2, p_role varchar2, p_active varchar2 default 'Y');

  -- the password was right at the bank: a session for a user of the book (EE-120: not one, or not active)
  procedure open_session(p_username varchar2, p_token_hash varchar2, p_client varchar2,
                         o_role out varchar2, o_expires out date);

  -- the user of a session, its life extended (EE-122: none, or expired)
  procedure check_session(p_token_hash varchar2, o_username out varchar2, o_role out varchar2);

  procedure close_session(p_token_hash varchar2);
end ee_auth;
/

create or replace package body ee_auth as

  procedure fail(p_no pls_integer, p_text varchar2) is
  begin
    raise_application_error(-20100 - p_no, 'EE-' || to_char(100 + p_no) || ': ' || p_text);
  end;

  procedure set_user(p_username varchar2, p_full_name varchar2, p_role varchar2, p_active varchar2 default 'Y') is
    v_name varchar2(30) := lower(trim(p_username));
    n number;
  begin
    if v_name is null or not regexp_like(v_name, '^[a-z0-9._-]{1,30}$') then
      fail(23, 'το όνομα χρήστη: γράμματα, ψηφία, . _ -');
    end if;
    if p_role is null or p_role not in ('VIEW', 'EDIT', 'ADMIN') then
      fail(24, 'ο ρόλος: VIEW, EDIT ή ADMIN');
    end if;
    merge into ee_user u using (select v_name username from dual) s on (u.username = s.username)
    when matched then update set full_name = p_full_name, role = p_role, active = nvl(p_active, 'Y')
    when not matched then insert (username, full_name, role, active) values (s.username, p_full_name, p_role, nvl(p_active, 'Y'));
    -- always someone who can let others in
    select count(*) into n from ee_user where role = 'ADMIN' and active = 'Y';
    if n = 0 then
      fail(21, 'πρέπει να μείνει τουλάχιστον ένας ενεργός ADMIN');
    end if;
    if nvl(p_active, 'Y') = 'N' then
      delete from ee_session where username = v_name;
    end if;
  end;

  procedure open_session(p_username varchar2, p_token_hash varchar2, p_client varchar2,
                         o_role out varchar2, o_expires out date) is
    v_name varchar2(30) := lower(trim(p_username));
  begin
    begin
      select role into o_role from ee_user where username = v_name and active = 'Y';
    exception
      when no_data_found then
        fail(20, 'ο χρήστης ' || v_name || ' δεν έχει πρόσβαση στα έσοδα-έξοδα: τον προσθέτει ένας ADMIN');
    end;
    delete from ee_session where expires_at < sysdate;        -- (the old ones, while here)
    o_expires := sysdate + c_hours / 24;
    insert into ee_session (token_hash, username, client, expires_at)
    values (p_token_hash, v_name, substr(p_client, 1, 60), o_expires);
    update ee_user set last_login = sysdate where username = v_name;
  end;

  procedure check_session(p_token_hash varchar2, o_username out varchar2, o_role out varchar2) is
  begin
    select s.username, u.role into o_username, o_role
      from ee_session s join ee_user u on u.username = s.username
     where s.token_hash = p_token_hash and s.expires_at > sysdate and u.active = 'Y';
    update ee_session set expires_at = sysdate + c_hours / 24 where token_hash = p_token_hash;
  exception
    when no_data_found then
      fail(22, 'η σύνδεση έληξε: μπες ξανά');
  end;

  procedure close_session(p_token_hash varchar2) is
  begin
    delete from ee_session where token_hash = p_token_hash;
  end;
end ee_auth;
/
