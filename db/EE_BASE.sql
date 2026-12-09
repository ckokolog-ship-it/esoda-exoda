-- EE_BASE.sql -- what every book has: the VAT rates, the kinds of documents, the usual categories.
-- Run by INSTALL.sql; merge: a second run adds what is missing and leaves what was changed by hand
-- (the rate of a VAT code that changed by law: EE_VAT by hand, or a new code).

merge into ee_vat t using (
  select '24' code, 24 rate, 'ΦΠΑ 24%' descr from dual union all
  select '13', 13, 'ΦΠΑ 13%' from dual union all
  select '6', 6, 'ΦΠΑ 6%' from dual union all
  select '17', 17, 'ΦΠΑ 17% (νησιά)' from dual union all
  select '9', 9, 'ΦΠΑ 9% (νησιά)' from dual union all
  select '4', 4, 'ΦΠΑ 4% (νησιά)' from dual union all
  select '0', 0, 'Χωρίς ΦΠΑ (απαλλαγή, μισθοί, εισφορές, προμήθειες)' from dual
) s on (t.code = s.code)
when not matched then insert (code, rate, descr) values (s.code, s.rate, s.descr);

merge into ee_doc_type t using (
  select 'ΤΠΥ' code, 'Τιμολόγιο παροχής υπηρεσιών' descr from dual union all
  select 'ΤΠ', 'Τιμολόγιο πώλησης' from dual union all
  select 'ΤΑ', 'Τιμολόγιο αγοράς' from dual union all
  select 'ΑΠΥ', 'Απόδειξη παροχής υπηρεσιών' from dual union all
  select 'ΑΛΠ', 'Απόδειξη λιανικής πώλησης' from dual union all
  select 'Ζ', 'Ημερήσια αναφορά Ζ (ταμειακή)' from dual union all
  select 'ΠΙΣ', 'Πιστωτικό' from dual union all
  select 'ΜΙΣΘ', 'Μισθοδοσία' from dual union all
  select 'ΕΦΚΑ', 'Εισφορές ΕΦΚΑ' from dual union all
  select 'ΤΡΑΠ', 'Κίνηση τράπεζας (χωρίς παραστατικό)' from dual union all
  select 'ΛΟΙΠ', 'Λοιπά' from dual
) s on (t.code = s.code)
when not matched then insert (code, descr) values (s.code, s.descr);

merge into ee_category t using (
  select 'I' kind, 'Πωλήσεις εμπορευμάτων' name, '24' vat_code from dual union all
  select 'I', 'Παροχή υπηρεσιών', '24' from dual union all
  select 'I', 'Λοιπά έσοδα', '0' from dual union all
  select 'E', 'Αγορές εμπορευμάτων', '24' from dual union all
  select 'E', 'Αμοιβές προσωπικού', '0' from dual union all
  select 'E', 'Εισφορές εργοδότη', '0' from dual union all
  select 'E', 'Ενοίκια', '0' from dual union all
  select 'E', 'Ρεύμα, νερό, τηλέφωνο', '24' from dual union all
  select 'E', 'Αμοιβές τρίτων (λογιστής κ.λπ.)', '24' from dual union all
  select 'E', 'Προμήθειες και έξοδα τράπεζας', '0' from dual union all
  select 'E', 'Φόροι και τέλη', '0' from dual union all
  select 'E', 'Λοιπά έξοδα', '24' from dual
) s on (t.kind = s.kind and t.name = s.name)
when not matched then insert (kind, name, vat_code) values (s.kind, s.name, s.vat_code);

commit;
