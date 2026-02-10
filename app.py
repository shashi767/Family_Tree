from flask import Flask, render_template, request, redirect, url_for, flash
from config import SQLALCHEMY_DATABASE_URI, SQLALCHEMY_TRACK_MODIFICATIONS
from models import db, Person, Family, Marriage, Parentchiled, Event, Media
from sqlalchemy import text, func, inspect
from datetime import datetime
import os
from werkzeug.utils import secure_filename

#--------------------------------
from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST
from flask import Response
import time
#-----------------------------------

app = Flask(__name__)


# Prometheus Metrics ------------------
REQUEST_COUNT = Counter(
    'flask_http_requests_total',
    'Total HTTP Requests',
    ['method', 'endpoint', 'http_status']
)

REQUEST_LATENCY = Histogram(
    'flask_http_request_duration_seconds',
    'HTTP Request latency',
    ['endpoint']
)
#-----------

# Automatically Track All Requests ----- This track- Method(GET,POST), Endpoints(/add_persion and all), Status(200, 302, 404) and Responce time
@app.before_request
def start_timer():
    request.start_time = time.time()

@app.after_request
def track_request(response):
    request_latency = time.time() - request.start_time

    REQUEST_COUNT.labels(
        method=request.method,
        endpoint=request.path,
        http_status=response.status_code
    ).inc()

    REQUEST_LATENCY.labels(
        endpoint=request.path
    ).observe(request_latency)

    return response
#-------------------------------------

app.config['SQLALCHEMY_DATABASE_URI'] = SQLALCHEMY_DATABASE_URI
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = SQLALCHEMY_TRACK_MODIFICATIONS
app.secret_key = 'dev-secret-change-me'  # TODO: move to environment variable

# Uploads config
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}
app.config['UPLOAD_FOLDER'] = os.path.join(app.root_path, 'static', 'uploads')
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16 MB

db.init_app(app)

def allowed_file(filename: str) -> bool:
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


with app.app_context():
    db.create_all()
    # Ensure uploads directory exists
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    # Add is_profile column if missing (portable approach)
    try:
        inspector = inspect(db.engine)
        media_cols = {col['name'] for col in inspector.get_columns('media')}
        if 'is_profile' not in media_cols:
            db.session.execute(text("ALTER TABLE media ADD COLUMN is_profile TINYINT(1) DEFAULT 0"))
            db.session.commit()
    except Exception:
        db.session.rollback()

#home page
@app.route('/')
def home():
    view = request.args.get('filter', 'all')

    if view == 'children':
        people = (db.session.query(Person)
            .join(Parentchiled, Parentchiled.child_id == Person.person_id)
            .distinct()
            .order_by(Person.first_name, Person.last_name)
            .all())
    elif view == 'parents':
        people = (db.session.query(Person)
            .join(Parentchiled, Parentchiled.parent_id == Person.person_id)
            .distinct()
            .order_by(Person.first_name, Person.last_name)
            .all())
    else:
        people = Person.query.order_by(Person.first_name, Person.last_name).all()
        view = 'all'

    return render_template('home.html', people=people, active_filter=view)

#add person
@app.route('/add_person', methods=['GET','POST'])
def add_person():
    next_url = request.args.get('next')
    if request.method == 'POST':
        first_name = request.form['first_name']
        last_name = request.form['last_name']
        gender = request.form['gender']
        dob_raw = request.form['dob']
        occupation = request.form['occupation']

        dob = datetime.strptime(dob_raw, '%Y-%m-%d').date() if dob_raw else None

        new_person = Person(first_name=first_name, last_name=last_name, gender=gender, dob=dob, occupation=occupation)
        db.session.add(new_person)
        db.session.commit()
        flash(f"Added {first_name} {last_name}.", "success")
        redirect_to = request.form.get('next') or next_url or url_for('home')
        return redirect(redirect_to)
    return render_template("add_person.html", next_url=next_url)

#find_person by name
@app.route('/find_person', methods=['GET','POST'])
def find_person():
    person_list = []
    if request.method == 'POST':
        name = request.form['name']
        person_list = Person.query.filter(Person.first_name.like(f"%{name}%") | Person.last_name.like(f"%{name}%")).all()
    return render_template('find_person.html', person_list=person_list)


#profile page(personal details, using person_id showing all details)
@app.route('/person/<int:person_id>')
def person_profile(person_id):
    person = Person.query.get(person_id)

    parents = (db.session.query(Person)
        .join(Parentchiled, Parentchiled.parent_id == Person.person_id)
        .filter(Parentchiled.child_id == person_id)
        .all())

    children = (db.session.query(Person)
        .join(Parentchiled, Parentchiled.child_id == Person.person_id)
        .filter(Parentchiled.parent_id == person_id)
        .all())

    # Spouses of this person
    spouses = (db.session.query(Person)
        .join(Marriage, ((Marriage.spouse1_id == Person.person_id) | (Marriage.spouse2_id == Person.person_id)))
        .filter((Marriage.spouse1_id == person_id) | (Marriage.spouse2_id == person_id))
        .filter(Person.person_id != person_id)
        .distinct()
        .all())

    # Profile photo: prefer explicit profile, else latest photo/image
    profile_media = (db.session.query(Media)
        .filter(Media.person_id == person_id, Media.is_profile == True)
        .order_by(Media.media_id.desc())
        .first())
    if not profile_media:
        profile_media = (db.session.query(Media)
            .filter(Media.person_id == person_id)
            .filter(func.lower(Media.media_type).in_(['photo', 'image']))
            .order_by(Media.upload_date.desc(), Media.media_id.desc())
            .first())
    profile_photo_url = profile_media.media_path if profile_media else None

    return render_template('profile.html', person=person, parents=parents, children=children, spouses=spouses, profile_photo_url=profile_photo_url)


@app.route('/create_family', methods=['GET', 'POST'])
def add_family():
    if request.method == 'POST':
        family_name = request.form['family_name']
        origin_place = request.form['origin_place']
        
        new_family = Family(family_name=family_name, origin_place=origin_place)
        db.session.add(new_family)
        db.session.commit()
        flash("Family created successfully.", "success")
        return redirect(url_for('home'))
    return render_template("create_family.html")


@app.route('/create_marriage', methods=['GET','POST'])
def create_marriage():
    next_url = request.args.get('next')
    if request.method == 'POST':
        sp1 = request.form['spouse1_id']
        sp2 = request.form['spouse2_id']
        marriage_date_raw = request.form['marriage_date']
        place = request.form['place']

        marriage_date = datetime.strptime(marriage_date_raw, '%Y-%m-%d').date() if marriage_date_raw else None

        new_marriage = Marriage(spouse1_id=sp1, spouse2_id=sp2, marriage_date=marriage_date, place=place)
        db.session.add(new_marriage)
        db.session.commit()
        flash("Marriage recorded successfully.", "success")
        redirect_to = request.form.get('next') or next_url or url_for('home')
        return redirect(redirect_to)

    people = Person.query.all()
    preselect_spouse1_id = request.args.get('person_id', type=int)
    return render_template("create_marriage.html", people=people, preselect_spouse1_id=preselect_spouse1_id, next_url=next_url)

@app.route('/add_parentchild', methods=['GET','POST'])
def add_parentchild():
    next_url = request.args.get('next')
    if request.method == 'POST':
        parent_id = request.form['parent_id']
        child_id = request.form['child_id']
        relationship_type = request.form['relationship_type']

        new_pc = Parentchiled(parent_id=parent_id, child_id=child_id, relationship_type=relationship_type)
        db.session.add(new_pc)
        db.session.commit()
        flash("Parent-child relationship added.", "success")
        redirect_to = request.form.get('next') or next_url or url_for('home')
        return redirect(redirect_to)

    people = Person.query.all()
    preselect_role = request.args.get('role')  # 'parent' or 'child'
    preselect_id = request.args.get('id', type=int)
    return render_template("add_parentchild.html", people=people, preselect_role=preselect_role, preselect_id=preselect_id, next_url=next_url)


@app.route('/add_event', methods=['GET','POST'])
def add_event():
    people = Person.query.all()  
    next_url = request.args.get('next')
    
    if request.method == 'POST':
        person_id = request.form.get('person_id')  
        event_name = request.form.get('event_name')
        event_date_raw = request.form.get('event_date')
        description = request.form.get('description')

        if not person_id:
            flash("Please select a person.", "warning")
            return render_template("add_event.html", people=people, next_url=next_url)

        event_date = datetime.strptime(event_date_raw, '%Y-%m-%d').date() if event_date_raw else None

        new_event = Event(
            person_id=person_id,
            event_name=event_name,
            event_date=event_date,
            description=description
        )
        db.session.add(new_event)
        db.session.commit()
        flash("Event added.", "success")
        redirect_to = request.form.get('next') or next_url or url_for('home')
        return redirect(redirect_to)

    return render_template("add_event.html", people=people, next_url=next_url)

@app.route('/add_media', methods=['GET','POST'])
def add_media():
    people = Person.query.all()
    next_url = request.args.get('next')
    preselect_person_id = request.args.get('person_id', type=int)

    if request.method == 'POST':
        person_id = request.form['person_id']
        media_type = request.form['media_type']
        media_path_text = request.form['media_path']
        upload_date_raw = request.form['upload_date']
        is_profile_flag = True if request.form.get('is_profile') == 'on' else False

        # Handle file upload if provided
        media_file = request.files.get('media_file')
        saved_path = None
        if media_file and media_file.filename and allowed_file(media_file.filename):
            filename = secure_filename(media_file.filename)
            name, ext = os.path.splitext(filename)
            filename = f"{int(datetime.utcnow().timestamp())}_{person_id}{ext.lower()}"
            dest = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            media_file.save(dest)
            saved_path = f"/static/uploads/{filename}"

        # Decide final media_path (uploaded file wins; else text URL)
        final_media_path = saved_path or media_path_text

        upload_date = datetime.strptime(upload_date_raw, '%Y-%m-%d').date() if upload_date_raw else None

        new_media = Media(person_id=person_id, media_type=media_type or ('Image' if saved_path else None), media_path=final_media_path, upload_date=upload_date, is_profile=is_profile_flag)
        db.session.add(new_media)
        db.session.flush()  # get media_id
        if is_profile_flag:
            db.session.query(Media).filter(Media.person_id == person_id, Media.media_id != new_media.media_id).update({Media.is_profile: False})
        db.session.commit()

        flash("Media added.", "success")
        redirect_to = request.form.get('next') or next_url or url_for('home')
        return redirect(redirect_to)

    return render_template("add_media.html", people=people, next_url=next_url, preselect_person_id=preselect_person_id)


@app.route('/add_person_full', methods=['GET', 'POST'])
def add_person_full():
    people = Person.query.all()  # For dropdowns to select parents, children, spouses
    next_url = request.args.get('next')
    if request.method == 'POST':
        # --- Person data ---
        first_name = request.form['first_name']
        last_name = request.form['last_name']
        gender = request.form['gender']
        dob_raw = request.form['dob']
        occupation = request.form['occupation']

        dob = datetime.strptime(dob_raw, '%Y-%m-%d').date() if dob_raw else None

        new_person = Person(first_name=first_name, last_name=last_name, gender=gender, dob=dob, occupation=occupation)
        db.session.add(new_person)
        db.session.flush()  # Get person_id without commit

        person_id = new_person.person_id

        # --- Parents ---
        parent_ids = request.form.getlist('parent_id[]')
        for pid in parent_ids:
            if pid:
                new_pc = Parentchiled(parent_id=pid, child_id=person_id, relationship_type="parent")
                db.session.add(new_pc)

        # --- Children ---
        child_ids = request.form.getlist('child_id[]')
        for cid in child_ids:
            if cid:
                new_pc = Parentchiled(parent_id=person_id, child_id=cid, relationship_type="child")
                db.session.add(new_pc)

        # --- Spouses / Marriage ---
        spouse_ids = request.form.getlist('spouse_id[]')
        marriage_dates = request.form.getlist('marriage_date[]')
        marriage_places = request.form.getlist('marriage_place[]')
        for s_id, m_date_raw, m_place in zip(spouse_ids, marriage_dates, marriage_places):
            if s_id:
                m_date = datetime.strptime(m_date_raw, '%Y-%m-%d').date() if m_date_raw else None
                new_marriage = Marriage(spouse1_id=person_id, spouse2_id=s_id, marriage_date=m_date, place=m_place)
                db.session.add(new_marriage)

        # --- Events ---
        event_names = request.form.getlist('event_name[]')
        event_dates = request.form.getlist('event_date[]')
        event_descs = request.form.getlist('event_desc[]')
        for name, e_date_raw, desc in zip(event_names, event_dates, event_descs):
            if name:
                e_date = datetime.strptime(e_date_raw, '%Y-%m-%d').date() if e_date_raw else None
                new_event = Event(person_id=person_id, event_name=name, event_date=e_date, description=desc)
                db.session.add(new_event)

        # --- Media ---
        media_types = request.form.getlist('media_type[]')
        media_paths = request.form.getlist('media_path[]')
        media_dates = request.form.getlist('media_date[]')
        for m_type, m_path, m_date_raw in zip(media_types, media_paths, media_dates):
            if m_path:
                m_date = datetime.strptime(m_date_raw, '%Y-%m-%d').date() if m_date_raw else None
                new_media = Media(person_id=person_id, media_type=m_type, media_path=m_path, upload_date=m_date)
                db.session.add(new_media)

        db.session.commit()
        flash("Person with related data saved successfully.", "success")
        redirect_to = request.form.get('next') or next_url or url_for('home')
        return redirect(redirect_to)

    return render_template("add_person_full.html", people=people, next_url=next_url)


@app.route('/family_tree/<int:person_id>')
def family_tree(person_id):
    # Redirect legacy route to the canonical tree view
    return redirect(url_for('show_tree', id=person_id), code=302)

@app.route("/tree/<int:id>")
def show_tree(id):
    person = Person.query.get(id)
    parents = db.session.query(Person).join(Parentchiled, Parentchiled.parent_id == Person.person_id).filter(Parentchiled.child_id == id).all()
    children = db.session.query(Person).join(Parentchiled, Parentchiled.child_id == Person.person_id).filter(Parentchiled.parent_id == id).all()
    spouses = (db.session.query(Person)
        .join(Marriage, ((Marriage.spouse1_id == Person.person_id) | (Marriage.spouse2_id == Person.person_id)))
        .filter((Marriage.spouse1_id == id) | (Marriage.spouse2_id == id))
        .filter(Person.person_id != id)
        .distinct()
        .all())

    # Fetch profile photo URLs for all displayed people in one query
    all_ids = {id} | {p.person_id for p in parents} | {c.person_id for c in children} | {s.person_id for s in spouses}
    photo_urls = {}
    if all_ids:
        media_rows = (db.session.query(Media)
            .filter(Media.person_id.in_(all_ids))
            .filter(func.lower(Media.media_type).in_(['photo', 'image']))
            .order_by(Media.person_id.asc(), Media.is_profile.desc(), Media.upload_date.desc(), Media.media_id.desc())
            .all())
        for m in media_rows:
            if m.person_id not in photo_urls:
                photo_urls[m.person_id] = m.media_path

    return render_template("tree.html", person=person, parents=parents, children=children, spouses=spouses, photo_urls=photo_urls)


@app.route('/metrics')
def metrics():
    return Response(generate_latest(), mimetype=CONTENT_TYPE_LATEST)


if __name__ == "__main__":
    app.run(host="0.0.0.0" ,debug=True, port=5000)

# Modification fot the github 