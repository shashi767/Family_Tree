#mapping of our tables to python class
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()

class Person(db.Model):
    __tablename__ = 'person'
    person_id = db.Column(db.Integer, primary_key=True)
    first_name = db.Column(db.String(50), nullable=False)
    last_name = db.Column(db.String(50), nullable=False)
    gender = db.Column(db.String(10))
    dob = db.Column(db.Date)
    occupation = db.Column(db.String(100))

class Family(db.Model):
    __tablename__ = 'family'
    family_id = db.Column(db.Integer, primary_key=True)
    family_name = db.Column(db.String(100))
    origin_place = db.Column(db.String(150))

class Marriage(db.Model):
    __tablename__ = 'marriage'
    marriage_id = db.Column(db.Integer, primary_key=True)
    # Keep existing DB column names but expose clean attribute names
    spouse1_id = db.Column('spause1_id', db.Integer, db.ForeignKey(Person.person_id, name='fk_spouse1'))
    spouse2_id = db.Column('spause2_id', db.Integer, db.ForeignKey(Person.person_id, name='fk_spouse2'))
    marriage_date = db.Column(db.Date)
    place = db.Column('palce', db.String(150))

class ParentChild(db.Model):
    __tablename__ = 'parentchild'
    pc_id = db.Column(db.Integer, primary_key=True)
    parent_id = db.Column(db.Integer, db.ForeignKey(Person.person_id))
    child_id = db.Column(db.Integer, db.ForeignKey(Person.person_id))
    relationship_type = db.Column(db.String(20))

# Backward-compatible alias (old name used in views)
Parentchiled = ParentChild

class Event(db.Model):
    __tablename__ = 'event'
    event_id = db.Column(db.Integer, primary_key=True)
    person_id = db.Column(db.Integer, db.ForeignKey(Person.person_id))
    event_name = db.Column(db.String(50))
    event_date = db.Column(db.Date)
    description = db.Column(db.Text)

class Media(db.Model):
    __tablename__ = 'media'
    media_id = db.Column(db.Integer, primary_key=True)
    person_id = db.Column(db.Integer, db.ForeignKey('person.person_id'))
    media_type = db.Column(db.String(20))
    media_path = db.Column(db.String(255))
    upload_date = db.Column(db.Date)
    is_profile = db.Column(db.Boolean, default=False)

# Modification fot the github 