-- EE_CORE.sql -- the rules of the book (the package EE_CORE): partners, categories, entries, the months.
-- Every program writes through it (the REST service, the integrations, SQL*Plus), so the rules are one.
-- Errors: raise_application_error -20100 .. -20199, the text in Greek, its code first (EE-1xx).

create or replace package ee_core as
  -- the Greek tax number (ΑΦΜ): 9 digits, its check digit; Y or N
  function afm_ok(p_afm varchar2) return varchar2;

  -- the VAT of a net amount at a code (rounded to the cent)
  function vat_of(p_net number, p_vat_code varchar2) return number;

  function new_partner(p_name varchar2, p_afm varchar2 default null, p_iban varchar2 default null) return number;
  procedure set_partner(p_id number, p_name varchar2, p_afm varchar2, p_iban varchar2, p_active varchar2);

  function new_category(p_kind varchar2, p_name varchar2, p_vat_code varchar2 default null,
                        p_e3_code varchar2 default null) return number;
  procedure set_category(p_id number, p_name varchar2, p_vat_code varchar2, p_e3_code varchar2, p_active varchar2);

  -- an entry: its kind is that of its category; the VAT: given (the document says so: up to 0.02 off the rate,
  -- the rounding of the issuer) or computed from the net; a source already there: that entry back, nothing new
  function add_entry(p_category_id number, p_date date, p_net number, p_vat_code varchar2 default null,
                     p_vat number default null, p_doc_type varchar2 default 'ΛΟΙΠ', p_doc_no varchar2 default null,
                     p_partner_id number default null, p_descr varchar2 default null,
                     p_paid_by varchar2 default 'BANK', p_source varchar2 default null) return number;
  -- an entry corrected (not cancelled; its month open, and the month it goes to)
  procedure set_entry(p_id number, p_category_id number, p_date date, p_net number, p_vat_code varchar2,
                      p_vat number, p_doc_type varchar2, p_doc_no varchar2, p_partner_id number, p_descr varchar2,
                      p_paid_by varchar2);
  procedure cancel_entry(p_id number, p_reason varchar2);

  -- a month closed (nothing in it changes any more) or opened again
  procedure close_month(p_year number, p_month number);
  procedure open_month(p_year number, p_month number);
  function month_closed(p_date date) return varchar2;
end ee_core;
/

create or replace package body ee_core as

  procedure fail(p_no pls_integer, p_text varchar2) is
  begin
    raise_application_error(-20100 - p_no, 'EE-' || to_char(100 + p_no) || ': ' || p_text);
  end;

  function afm_ok(p_afm varchar2) return varchar2 is
    s pls_integer := 0;
  begin
    if p_afm is null or not regexp_like(p_afm, '^[0-9]{9}$') or p_afm = '000000000' then
      return 'N';
    end if;
    for i in 1 .. 8 loop
      s := s + to_number(substr(p_afm, i, 1)) * power(2, 9 - i);
    end loop;
    return case when mod(mod(s, 11), 10) = to_number(substr(p_afm, 9, 1)) then 'Y' else 'N' end;
  end;

  function rate_of(p_vat_code varchar2) return number is
    r number;
  begin
    select rate into r from ee_vat where code = p_vat_code;
    return r;
  exception
    when no_data_found then
      fail(1, 'δεν υπάρχει ο κωδικός ΦΠΑ ' || p_vat_code);
  end;

  function vat_of(p_net number, p_vat_code varchar2) return number is
  begin
    return round(p_net * rate_of(p_vat_code) / 100, 2);
  end;

  procedure check_partner(p_name varchar2, p_afm varchar2, p_id number) is
    n number;
  begin
    if trim(p_name) is null then
      fail(2, 'το όνομα του συναλλασσόμενου');
    end if;
    if p_afm is not null and afm_ok(p_afm) = 'N' then
      fail(3, 'λάθος ΑΦΜ: ' || p_afm);
    end if;
    select count(*) into n from ee_partner where afm = p_afm and id <> nvl(p_id, -1);
    if n > 0 then
      fail(4, 'υπάρχει ήδη συναλλασσόμενος με ΑΦΜ ' || p_afm);
    end if;
  end;

  function new_partner(p_name varchar2, p_afm varchar2 default null, p_iban varchar2 default null) return number is
    v_id number;
  begin
    check_partner(p_name, p_afm, null);
    insert into ee_partner (name, afm, iban) values (trim(p_name), p_afm, upper(replace(p_iban, ' ')))
    returning id into v_id;
    return v_id;
  end;

  procedure set_partner(p_id number, p_name varchar2, p_afm varchar2, p_iban varchar2, p_active varchar2) is
  begin
    check_partner(p_name, p_afm, p_id);
    update ee_partner set name = trim(p_name), afm = p_afm, iban = upper(replace(p_iban, ' ')),
                          active = nvl(p_active, active)
     where id = p_id;
    if sql%rowcount = 0 then
      fail(5, 'δεν υπάρχει ο συναλλασσόμενος ' || p_id);
    end if;
  end;

  function new_category(p_kind varchar2, p_name varchar2, p_vat_code varchar2 default null,
                        p_e3_code varchar2 default null) return number is
    v_id number;
    n number;
  begin
    if p_kind not in ('I', 'E') or p_kind is null then
      fail(6, 'το είδος: I (έσοδο) ή E (έξοδο)');
    end if;
    if trim(p_name) is null then
      fail(7, 'το όνομα της κατηγορίας');
    end if;
    select count(*) into n from ee_category where kind = p_kind and name = trim(p_name);
    if n > 0 then
      fail(8, 'υπάρχει ήδη η κατηγορία ' || trim(p_name));
    end if;
    if p_vat_code is not null then
      n := rate_of(p_vat_code);
    end if;
    insert into ee_category (kind, name, vat_code, e3_code) values (p_kind, trim(p_name), p_vat_code, p_e3_code)
    returning id into v_id;
    return v_id;
  end;

  procedure set_category(p_id number, p_name varchar2, p_vat_code varchar2, p_e3_code varchar2, p_active varchar2) is
    n number;
  begin
    if trim(p_name) is null then
      fail(7, 'το όνομα της κατηγορίας');
    end if;
    if p_vat_code is not null then
      n := rate_of(p_vat_code);
    end if;
    update ee_category set name = trim(p_name), vat_code = p_vat_code, e3_code = p_e3_code,
                           active = nvl(p_active, active)
     where id = p_id;
    if sql%rowcount = 0 then
      fail(9, 'δεν υπάρχει η κατηγορία ' || p_id);
    end if;
  exception
    when dup_val_on_index then
      fail(8, 'υπάρχει ήδη η κατηγορία ' || trim(p_name));
  end;

  function month_closed(p_date date) return varchar2 is
    n number;
  begin
    select count(*) into n from ee_period
     where year = extract(year from p_date) and month = extract(month from p_date) and closed = 'Y';
    return case when n > 0 then 'Y' else 'N' end;
  end;

  -- the kind of a category and its default VAT; an inactive one takes no new entry
  procedure category(p_id number, o_kind out varchar2, o_vat out varchar2, p_new boolean) is
    v_active varchar2(1);
  begin
    select kind, vat_code, active into o_kind, o_vat, v_active from ee_category where id = p_id;
    if p_new and v_active = 'N' then
      fail(18, 'η κατηγορία δεν είναι ενεργή');
    end if;
  exception
    when no_data_found then
      fail(9, 'δεν υπάρχει η κατηγορία ' || p_id);
  end;

  -- the VAT code and amount of an entry, checked: up to 0.02 off the rate (the rounding of the issuer); a Z up to
  -- 0.5% of its net (its VAT is the sum of that of its receipts, each rounded)
  procedure amounts(p_net number, p_vat_code varchar2, p_vat number, p_cat_vat varchar2, p_doc_type varchar2,
                    o_code out varchar2, o_vat out number) is
    v_calc number;
  begin
    if p_net is null then
      fail(11, 'το καθαρό ποσό');
    end if;
    o_code := coalesce(p_vat_code, p_cat_vat, '0');
    v_calc := vat_of(p_net, o_code);
    o_vat := nvl(p_vat, v_calc);
    if abs(o_vat - v_calc) > case when p_doc_type = 'Ζ' then greatest(0.02, abs(p_net) * 0.005) else 0.02 end then
      fail(12, 'ο ΦΠΑ ' || to_char(o_vat, 'FM999999990.00') || ' δεν είναι ' || o_code || '% του '
               || to_char(p_net, 'FM999999990.00') || ' (' || to_char(v_calc, 'FM999999990.00') || ')');
    end if;
  end;

  function add_entry(p_category_id number, p_date date, p_net number, p_vat_code varchar2 default null,
                     p_vat number default null, p_doc_type varchar2 default 'ΛΟΙΠ', p_doc_no varchar2 default null,
                     p_partner_id number default null, p_descr varchar2 default null,
                     p_paid_by varchar2 default 'BANK', p_source varchar2 default null) return number is
    v_id number;
    v_kind varchar2(1);
    v_cat_vat varchar2(3);
    v_code varchar2(3);
    v_vat number;
  begin
    if p_source is not null then
      begin
        select id into v_id from ee_entry where source = p_source;
        return v_id;                                 -- (sent again: the one there is)
      exception
        when no_data_found then null;
      end;
    end if;
    if p_date is null then
      fail(13, 'η ημερομηνία');
    end if;
    category(p_category_id, v_kind, v_cat_vat, true);
    amounts(p_net, p_vat_code, p_vat, v_cat_vat, p_doc_type, v_code, v_vat);
    if month_closed(p_date) = 'Y' then
      fail(10, 'ο μήνας ' || to_char(p_date, 'MM/YYYY') || ' είναι κλειστός');
    end if;
    insert into ee_entry (kind, entry_date, doc_type, doc_no, partner_id, category_id, descr, vat_code, net, vat,
                          gross, paid_by, source)
    values (v_kind, trunc(p_date), nvl(p_doc_type, 'ΛΟΙΠ'), p_doc_no, p_partner_id, p_category_id, p_descr,
            v_code, p_net, v_vat, p_net + v_vat, nvl(p_paid_by, 'BANK'), p_source)
    returning id into v_id;
    return v_id;
  exception
    when dup_val_on_index then                       -- the same source, at the same time, from another session
      select id into v_id from ee_entry where source = p_source;
      return v_id;
  end;

  procedure set_entry(p_id number, p_category_id number, p_date date, p_net number, p_vat_code varchar2,
                      p_vat number, p_doc_type varchar2, p_doc_no varchar2, p_partner_id number, p_descr varchar2,
                      p_paid_by varchar2) is
    v_status varchar2(1);
    v_kind varchar2(1);
    v_cat_vat varchar2(3);
    v_code varchar2(3);
    v_vat number;
  begin
    begin
      select status into v_status from ee_entry where id = p_id for update;
    exception
      when no_data_found then
        fail(14, 'δεν υπάρχει η εγγραφή ' || p_id);
    end;
    if v_status = 'X' then
      fail(15, 'η εγγραφή είναι ακυρωμένη');
    end if;
    category(p_category_id, v_kind, v_cat_vat, false);
    amounts(p_net, p_vat_code, p_vat, v_cat_vat, p_doc_type, v_code, v_vat);
    update ee_entry set kind = v_kind, category_id = p_category_id, entry_date = trunc(p_date), net = p_net,
                        vat_code = v_code, vat = v_vat, gross = p_net + v_vat, doc_type = nvl(p_doc_type, doc_type),
                        doc_no = p_doc_no, partner_id = p_partner_id, descr = p_descr,
                        paid_by = nvl(p_paid_by, paid_by)
     where id = p_id;
  end;

  procedure cancel_entry(p_id number, p_reason varchar2) is
  begin
    if trim(p_reason) is null then
      fail(16, 'ο λόγος της ακύρωσης');
    end if;
    update ee_entry set status = 'X', cancel_reason = trim(p_reason) where id = p_id and status = 'A';
    if sql%rowcount = 0 then
      fail(14, 'δεν υπάρχει ενεργή εγγραφή ' || p_id);
    end if;
  end;

  procedure check_month(p_year number, p_month number) is
  begin
    if p_year is null or p_year not between 2000 and 2100 or p_month is null or p_month not between 1 and 12 then
      fail(17, 'λάθος μήνας ' || p_month || '/' || p_year);
    end if;
  end;

  procedure close_month(p_year number, p_month number) is
  begin
    check_month(p_year, p_month);
    merge into ee_period p using (select p_year year, p_month month from dual) s
    on (p.year = s.year and p.month = s.month)
    when matched then update set closed = 'Y', closed_at = sysdate, closed_by = nvl(sys_context('userenv', 'client_identifier'), user)
    when not matched then insert (year, month, closed, closed_at, closed_by) values (s.year, s.month, 'Y', sysdate, nvl(sys_context('userenv', 'client_identifier'), user));
  end;

  procedure open_month(p_year number, p_month number) is
  begin
    check_month(p_year, p_month);
    update ee_period set closed = 'N', closed_at = sysdate, closed_by = nvl(sys_context('userenv', 'client_identifier'), user) where year = p_year and month = p_month;
  end;
end ee_core;
/
