import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
import test_email_auth as auth_tests

server = auth_tests.server
ROOT = Path(__file__).resolve().parents[1]


class ResearchTests(unittest.TestCase):
    setUp = auth_tests.EmailAuthTests.setUp
    post = auth_tests.EmailAuthTests.post
    start = auth_tests.EmailAuthTests.start
    finish = auth_tests.EmailAuthTests.finish
    db = auth_tests.EmailAuthTests.db

    def user(self, role, name=None, **fields):
        name = name or role
        with server.app.app_context():
            uid = server.execute("INSERT INTO users(name,email,password_hash,role) VALUES (?,?,?,?)",
                                 (name, name + '@example.test', server.generate_password_hash('Password123'), role))
            if fields:
                server.execute('UPDATE users SET ' + ','.join(k + '=?' for k in fields) + ' WHERE id=?',
                               (*fields.values(), uid))
        return uid

    def client_as(self, uid):
        client = server.app.test_client()
        with client.session_transaction() as state:
            state['uid'] = uid
        return client

    def lab(self, owner):
        client = self.client_as(owner)
        data = self.post('/api/labs', {'name': 'Исследовательская лаборатория', 'direction': 'Схемотехника',
                        'address': 'Москва, улица Научная, 1', 'price': 1000,
                        'equipment': 'Осциллограф | 100 МГц\nПаяльная станция',
                        'safety': 'Работать в очках', 'description': 'Исследования датчиков'}, client=client)
        return data['id']

    def project(self, client):
        return self.post('/api/projects', {'title': 'Исследование датчиков',
                        'description': 'Проверяем точность датчиков при изменении температуры.',
                        'stage': 1, 'needs': 'осциллограф'}, client=client)['id']

    def book(self, client, lab, project=None, time='10:00', status=200):
        return self.post(f'/api/labs/{lab}/book', {'day': server.booking_days()[0].isoformat(), 'time': time,
                        'purpose': 'Исследование погрешности датчиков температуры', 'project_id': project,
                        'safety': True}, status=status, client=client)

    def test_human_registration_needs_only_email_and_role(self):
        self.post('/api/register', {'role': 'school', 'contact': 'new@example.test', 'agree': True})
        self.post('/api/verify', {'code': '123456'})
        self.post('/api/set-password', {'password': 'Password123', 'password2': 'Password123'})
        user = self.db('SELECT * FROM users')[0]
        self.assertEqual(user['name'], 'Участник')
        self.assertEqual(user['email'], 'new@example.test')
        self.assertIsNone(user['phone'])

    def test_organization_fields_survive_verification(self):
        payload = {'role': 'partner', 'name': 'Лаборатория исследований', 'contact': 'lab@example.test',
                   'agree': True, 'city': 'Москва', 'address': 'Москва, Научная улица, 1',
                   'resources': 'Осциллограф, паяльная станция, материалы для прототипов',
                   'contact_person': 'Иван Петров'}
        self.post('/api/register', payload)
        self.assertEqual(self.db('SELECT * FROM users'), [])
        self.post('/api/verify', {'code': '123456'})
        self.post('/api/set-password', {'password': 'Password123', 'password2': 'Password123'})
        user = self.db('SELECT * FROM users')[0]
        for key in ('city', 'address', 'resources', 'contact_person'):
            self.assertEqual(user[key], payload[key])
        self.assertEqual(user['role'], 'partner')

    def test_organization_requires_name_address_and_resources(self):
        payload = {'role': 'partner', 'contact': 'lab@example.test', 'agree': True}
        self.post('/api/register', payload, 400)
        payload['name'] = 'Лаборатория'
        self.post('/api/register', payload, 400)
        payload['address'] = 'Москва, улица Научная, 1'
        self.post('/api/register', payload, 400)
        self.smtp.send_message.assert_not_called()

    def test_student_profile_and_contact_privacy(self):
        uid = self.user('school', city='Москва')
        client = self.client_as(uid)
        data = {'name': 'Анна Исследователь', 'city': 'Казань', 'place': 'Школа № 10', 'grade': '9 класс',
                'organization': 'Исследовательская команда «Квант»', 'about': 'Разрабатываю датчики',
                'achievements': 'Публикация результатов исследования\nПрототип метеостанции',
                'github_url': 'https://github.com/anna/research', 'show_contacts': False}
        self.post('/api/profile', data, client=client)
        public = self.client.get(f'/api/users/{uid}').get_json()['user']
        for key in data:
            if key != 'show_contacts': self.assertEqual(public[key], data[key])
        self.assertNotIn('email', public)
        self.assertNotIn('phone', public)
        self.assertNotIn('birth_date', public)
        own = client.get('/api/profile').get_json()['user']
        self.assertEqual(own['email'], 'school@example.test')

    def test_mentor_education_and_research_experience(self):
        uid = self.user('mentor')
        client = self.client_as(uid)
        data = {'name': 'Научный Наставник', 'place': 'МАИ', 'organization': 'Лаборатория материалов',
                'education': 'МАИ, материаловедение, кандидат технических наук',
                'topics': 'Постановка эксперимента и анализ результатов',
                'mentoring_experience': 'Три исследовательские команды, две публикации',
                'direction': 'Материаловедение'}
        self.post('/api/profile', data, client=client)
        public = self.client.get(f'/api/users/{uid}').get_json()['user']
        for key, value in data.items(): self.assertEqual(public[key], value)

    def test_unsafe_links_rejected(self):
        uid = self.user('student')
        client = self.client_as(uid)
        for link in ('javascript:alert(1)', 'data:text/html,test', 'https://user:password@example.test', 'ftp://git.test'):
            self.post('/api/profile', {'name': 'Исследователь', 'github_url': link}, 400, client=client)
        self.post('/api/profile', {'name': 'Исследователь', 'github_url': 'https://gitlab.com/team/project'}, client=client)

    def test_only_organizations_create_laboratories(self):
        owner = self.user('partner', address='Москва, Научная улица, 1')
        lab = self.lab(owner)
        detail = self.client.get(f'/api/labs/{lab}').get_json()
        self.assertEqual(detail['lab']['owner_id'], owner)
        self.assertEqual(detail['lab']['address'], 'Москва, улица Научная, 1')
        self.assertEqual(len(detail['equipment']), 2)
        student = self.client_as(self.user('student'))
        self.post('/api/labs', {'name': 'Чужая лаборатория'}, 403, client=student)

    def test_application_contains_profile_projects_and_research_topic(self):
        owner = self.user('partner')
        lab = self.lab(owner)
        pupil = self.user('school', 'anna', place='Школа № 15', city='Москва', achievements='Научная публикация')
        client = self.client_as(pupil)
        project = self.project(client)
        booking = self.book(client, lab, project)
        org = self.client_as(owner).get('/api/org').get_json()
        app = next(b for b in org['bookings'] if b['id'] == booking['id'])
        self.assertEqual(app['status'], 'pending')
        self.assertEqual(app['applicant']['place'], 'Школа № 15')
        self.assertEqual(app['applicant']['achievements'], 'Научная публикация')
        self.assertEqual(app['project']['id'], project)
        self.assertEqual(app['projects'][0]['id'], project)
        self.assertIn('Исследование', app['purpose'])
        self.assertEqual(org['participants'][0]['people'], [])

    def test_roster_tracks_approvals_revocations_and_no_shows(self):
        owner = self.user('partner')
        org = self.client_as(owner)
        lab = self.lab(owner)
        pupil = self.user('school')
        pupil_client = self.client_as(pupil)
        b1 = self.book(pupil_client, lab)['id']
        self.post(f'/api/bookings/{b1}/approve', client=org)
        b2 = self.book(pupil_client, lab, time='12:00')['id']
        self.post(f'/api/bookings/{b2}/approve', client=org)
        roster = org.get(f'/api/labs/{lab}/participants').get_json()['participants']
        self.assertEqual(len(roster), 1)
        self.assertEqual(roster[0]['id'], pupil)
        self.assertEqual(roster[0]['bookings_count'], 2)
        self.post(f'/api/bookings/{b1}/revoke', client=org)
        self.assertEqual(org.get(f'/api/labs/{lab}/participants').get_json()['participants'][0]['bookings_count'], 1)
        self.db('UPDATE bookings SET day=? WHERE id=?', (server.dt.date.today().isoformat(), b2))
        self.post(f'/api/bookings/{b2}/outcome', {'outcome': 'no_show'}, client=org)
        self.assertEqual(org.get(f'/api/labs/{lab}/participants').get_json()['participants'], [])
        self.post(f'/api/bookings/{b2}/outcome', {'outcome': 'ok'}, client=org)
        self.assertEqual(len(org.get(f'/api/labs/{lab}/participants').get_json()['participants']), 1)

    def test_rosters_are_private_to_owner(self):
        owner = self.user('partner', 'owner')
        lab = self.lab(owner)
        self.assertEqual(self.client.get(f'/api/labs/{lab}/participants').status_code, 401)
        for role in ('school', 'mentor', 'partner'):
            client = self.client_as(self.user(role, role + 'other'))
            self.assertEqual(client.get(f'/api/labs/{lab}/participants').status_code, 403)
        student = self.client_as(self.user('student'))
        self.assertEqual(student.get('/api/org').status_code, 403)

    def test_booking_rejects_short_topic_and_someone_elses_project(self):
        owner = self.user('partner')
        lab = self.lab(owner)
        student = self.client_as(self.user('student', 'first'))
        other = self.client_as(self.user('student', 'second'))
        project = self.project(other)
        self.book(student, lab, project, status=403)
        self.post(f'/api/labs/{lab}/book', {'day': server.booking_days()[0].isoformat(), 'time': '10:00',
                  'purpose': '', 'safety': True}, 400, client=student)

    def test_concurrent_booking_has_one_winner(self):
        owner = self.user('partner')
        lab = self.lab(owner)
        clients = [self.client_as(self.user('student', 'one')), self.client_as(self.user('student', 'two'))]
        payload = {'day': server.booking_days()[0].isoformat(), 'time': '10:00', 'safety': True,
                   'purpose': 'Исследование точности измерительных приборов'}
        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(lambda c: c.post(f'/api/labs/{lab}/book', json=payload).status_code, clients))
        self.assertEqual(sorted(statuses), [200, 409])
        self.assertEqual(len(self.db('SELECT * FROM bookings')), 1)

    def test_old_database_upgrade_preserves_all_records(self):
        legacy = Path(self.temp.name) / 'legacy.db'
        with sqlite3.connect(legacy) as db:
            db.executescript((ROOT / 'tests/fixtures/previous_schema.sql').read_text())
            db.execute("INSERT INTO users(id,name,email,password_hash,role,place) VALUES (1,'Ученица','old@example.test','hash','school','Школа № 5')")
            db.execute("INSERT INTO users(id,name,email,password_hash,role) VALUES (2,'Организация','lab@example.test','hash','partner')")
            db.execute("INSERT INTO labs(id,owner_id,name,org,direction,price,safety) VALUES (1,2,'Старая лаборатория','Организация','Схемотехника',0,'Очки')")
            db.execute("INSERT INTO projects(id,user_id,title,description) VALUES (1,1,'Старый проект','Исследование')")
            db.execute("INSERT INTO bookings(id,lab_id,user_id,day,time,purpose,status) VALUES (1,1,1,'2026-10-25','10:00','Исследование','approved')")
            db.execute("INSERT INTO verifications(purpose,contact,contact_type,name,role,code_hash,expires_at,last_sent_at) VALUES ('register','pending@example.test','email','Участник','student','hash',9999999999,1)")
        server.DB_PATH = str(legacy)
        with server.app.app_context():
            server.init_db(); server.init_db()
            self.assertEqual(server.query('SELECT place FROM users WHERE id=1', one=True)[0], 'Школа № 5')
            self.assertEqual(server.query('SELECT status FROM bookings WHERE id=1', one=True)[0], 'approved')
            self.assertEqual(server.query('SELECT title FROM projects WHERE id=1', one=True)[0], 'Старый проект')
            self.assertIsNone(server.query('SELECT project_id FROM bookings WHERE id=1', one=True)[0])
            self.assertIsNone(server.query('SELECT resources FROM verifications', one=True)[0])
            self.assertEqual(server.query('PRAGMA foreign_key_check'), [])
        self.assertEqual(self.client.get('/api/users/1').status_code, 200)
        self.assertEqual(len(self.client_as(2).get('/api/org').get_json()['participants'][0]['people']), 1)


class UpdateScriptTests(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location('updater', ROOT / 'update-server.py')
        self.updater = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.updater)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.target = base / 'live'; self.source = base / 'release'; self.backups = base / 'backups'
        for folder in (self.target, self.source):
            folder.mkdir(); (folder/'public').mkdir()
            (folder/'app.py').write_text('VERSION = "old"\n')
            (folder/'notify.py').write_text('def send(): pass\n')
            (folder/'schema.sql').write_text('-- schema\n')
        (self.source/'app.py').write_text('VERSION = "new"\n')
        (self.source/'public/new.html').write_text('new page')
        (self.target/'.venv/bin').mkdir(parents=True)
        (self.target/'.venv/bin/python').write_text('interpreter')
        (self.target/'.env').write_text('SMTP_PASSWORD=KEEP_THIS_SECRET\n')
        (self.target/'.secret_key').write_text('KEEP_THIS_KEY')
        # Even if accidentally present in staging, runtime files must never be copied.
        (self.source/'.env').write_text('SMTP_PASSWORD=WRONG')
        (self.source/'.secret_key').write_text('WRONG_KEY')
        with sqlite3.connect(self.target/'nauchkhod.db') as db:
            db.execute('CREATE TABLE valuable_data(value TEXT)')
            db.execute("INSERT INTO valuable_data VALUES ('keep')")
        self.commands=[]
        self.run=lambda command, **kwargs: self.commands.append(command)

    def test_update_keeps_settings_database_and_makes_snapshot(self):
        backup=self.updater.deploy(self.source,self.target,self.backups,run=self.run,health=lambda:True,owner=(os.getuid(),os.getgid()))
        self.assertIn('new', (self.target/'app.py').read_text())
        self.assertEqual((self.target/'.env').read_text(), 'SMTP_PASSWORD=KEEP_THIS_SECRET\n')
        self.assertEqual((self.target/'.secret_key').read_text(), 'KEEP_THIS_KEY')
        with sqlite3.connect(backup/'database.sqlite') as db:
            self.assertEqual(db.execute('SELECT value FROM valuable_data').fetchone()[0], 'keep')
        self.assertTrue((backup/'code/app.py').exists())
        self.assertTrue((backup/'.env').exists())
        self.assertIn(['systemctl','start','nauchkhod'], self.commands)

    def test_failed_health_rolls_back_code_without_touching_data(self):
        with self.assertRaises(RuntimeError):
            self.updater.deploy(self.source,self.target,self.backups,run=self.run,health=lambda:False,owner=(os.getuid(),os.getgid()))
        self.assertIn('old', (self.target/'app.py').read_text())
        self.assertFalse((self.target/'public/new.html').exists())
        self.assertEqual((self.target/'.secret_key').read_text(), 'KEEP_THIS_KEY')
        with sqlite3.connect(self.target/'nauchkhod.db') as db:
            self.assertEqual(db.execute('SELECT value FROM valuable_data').fetchone()[0], 'keep')

    def test_update_cannot_run_from_live_directory(self):
        with self.assertRaises(RuntimeError):
            self.updater.deploy(self.target,self.target,self.backups,run=self.run,owner=(os.getuid(),os.getgid()))
        self.assertEqual(self.commands, [])

    def test_external_database_path_is_backed_up(self):
        external = self.target.parent/'external.sqlite'
        with sqlite3.connect(external) as db:
            db.execute('CREATE TABLE external_data(value TEXT)')
            db.execute("INSERT INTO external_data VALUES ('external keep')")
        (self.target/'.env').write_text('SMTP_PASSWORD=KEEP_THIS_SECRET\nDB_PATH='+str(external)+'\n')
        backup=self.updater.deploy(self.source,self.target,self.backups,run=self.run,health=lambda:True,owner=(os.getuid(),os.getgid()))
        with sqlite3.connect(backup/'database.sqlite') as db:
            self.assertEqual(db.execute('SELECT value FROM external_data').fetchone()[0], 'external keep')


if __name__ == '__main__':
    unittest.main()
