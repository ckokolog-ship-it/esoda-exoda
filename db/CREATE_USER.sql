-- CREATE_USER.sql -- the owner of the book of income and expenses, once, as SYSTEM, in its pluggable database:
--
--   sqlplus system@FREEPDB1 @CREATE_USER.sql
--
-- It asks for the password of the new user (it is not written in any file of the repo).
-- Then: sqlplus ee@FREEPDB1 @INSTALL.sql demo
set verify off
accept ee_pw char prompt 'Password of the user EE: ' hide
create user ee identified by "&ee_pw"
  default tablespace users quota unlimited on users;
grant create session, create table, create view, create sequence, create procedure,
      create trigger, create type, create synonym to ee;
undefine ee_pw
prompt == user EE: OK
exit
