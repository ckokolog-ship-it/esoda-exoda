-- EE_DEMO.sql -- demo rows (INSTALL.sql demo): partners "(lab)" without a tax number, and the entries of the
-- first months of this year (sales, purchases, rent, wages, the accountant, the bank). Lab data only: no real
-- company, ΑΦΜ or IBAN. A second run adds nothing (each entry has its source DEMO:<n>).
set serveroutput on
declare
  y number := extract(year from sysdate);
  sup number;
  own number;
  acc number;
  cus number;
  e number;
  n pls_integer := 0;

  function p(p_name varchar2) return number is
    v number;
  begin
    select id into v from ee_partner where name = p_name;
    return v;
  exception
    when no_data_found then
      return ee_core.new_partner(p_name);
  end;

  function c(p_kind varchar2, p_name varchar2) return number is
    v number;
  begin
    select id into v from ee_category where kind = p_kind and name = p_name;
    return v;
  end;

  procedure add(p_kind varchar2, p_cat varchar2, p_month number, p_day number, p_net number, p_doc varchar2,
                p_partner number, p_descr varchar2, p_vat varchar2 default null, p_paid varchar2 default 'BANK') is
  begin
    n := n + 1;
    if to_date(y || '-' || p_month || '-' || p_day, 'YYYY-MM-DD') > trunc(sysdate) then
      return;                                        -- (not in the future)
    end if;
    e := ee_core.add_entry(c(p_kind, p_cat), to_date(y || '-' || p_month || '-' || p_day, 'YYYY-MM-DD'), p_net,
                           p_vat, null, p_doc, 'D-' || p_month || '-' || n, p_partner, p_descr, p_paid, 'DEMO:' || n);
  end;
begin
  sup := p('Χονδρέμπορος τροφίμων (lab)');
  own := p('Ιδιοκτήτης ακινήτου (lab)');
  acc := p('Λογιστικό γραφείο (lab)');
  cus := p('Πελάτης χονδρικής (lab)');
  for m in 1 .. 3 loop
    add('I', 'Πωλήσεις εμπορευμάτων', m, 28, 13800 + 200 * m, 'Ζ', null, 'Πωλήσεις λιανικής του μήνα', '13', 'CASH');
    add('I', 'Πωλήσεις εμπορευμάτων', m, 15, 1200, 'ΤΠ', cus, 'Πώληση χονδρικής');
    add('E', 'Αγορές εμπορευμάτων', m, 5, 5100 + 100 * m, 'ΤΑ', sup, 'Τρόφιμα', '13');
    add('E', 'Αγορές εμπορευμάτων', m, 20, 900, 'ΤΑ', sup, 'Είδη καθαριότητας');
    add('E', 'Ενοίκια', m, 1, 800, 'ΛΟΙΠ', own, 'Ενοίκιο καταστήματος');
    add('E', 'Ρεύμα, νερό, τηλέφωνο', m, 12, 260, 'ΛΟΙΠ', null, 'Λογαριασμός ρεύματος', '6');
    add('E', 'Αμοιβές προσωπικού', m, 28, 2850, 'ΜΙΣΘ', null, 'Μισθοδοσία του μήνα');
    add('E', 'Εισφορές εργοδότη', m, 28, 640, 'ΕΦΚΑ', null, 'Εισφορές του μήνα');
    add('E', 'Αμοιβές τρίτων (λογιστής κ.λπ.)', m, 10, 150, 'ΤΠΥ', acc, 'Αμοιβή λογιστή');
    add('E', 'Προμήθειες και έξοδα τράπεζας', m, 27, 12.5, 'ΤΡΑΠ', null, 'Προμήθειες POS και εμβασμάτων');
  end loop;
  commit;
  dbms_output.put_line('   demo: ' || n || ' entries (those not in the future)');
end;
/
