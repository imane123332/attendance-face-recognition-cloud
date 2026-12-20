-- 002_seed.sql (demo data)
INSERT INTO users (id, email, full_name, role, password_hash)
VALUES
  ('11111111-1111-1111-1111-111111111111','admin@demo.local','Admin Demo','admin','$2b$12$demo_hash_replace'),
  ('22222222-2222-2222-2222-222222222222','teacher@demo.local','Prof Demo','teacher','$2b$12$demo_hash_replace')
ON CONFLICT (email) DO NOTHING;

INSERT INTO modules (id, code, name, teacher_id)
VALUES ('33333333-3333-3333-3333-333333333333','CLOUD101','Architecture des services cloud','22222222-2222-2222-2222-222222222222')
ON CONFLICT (code) DO NOTHING;

INSERT INTO students (id, student_number, first_name, last_name, email, consent_biometric, consent_at) VALUES
  ('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa','S001','Sara','Amrani','sara@demo.local',true,NOW()),
  ('bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb','S002','Youssef','El Idrissi','youssef@demo.local',true,NOW()),
  ('cccccccc-cccc-cccc-cccc-cccccccccccc','S003','Imane','Bennani','imane@demo.local',true,NOW())
ON CONFLICT (student_number) DO NOTHING;

INSERT INTO enrollments (student_id, module_id, academic_year) VALUES
  ('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa','33333333-3333-3333-3333-333333333333','2025-2026'),
  ('bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb','33333333-3333-3333-3333-333333333333','2025-2026'),
  ('cccccccc-cccc-cccc-cccc-cccccccccccc','33333333-3333-3333-3333-333333333333','2025-2026')
ON CONFLICT DO NOTHING;
