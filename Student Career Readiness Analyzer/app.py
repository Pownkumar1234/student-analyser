from flask import Flask, render_template, request, redirect, url_for, session, jsonify, flash
from flask_sqlalchemy import SQLAlchemy
import sqlite3
import pandas as pd
import os
import json
import csv
from io import StringIO

app = Flask(__name__)
app.secret_key = 'skill_gap_mirror_secret'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///database.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)

# Models
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password = db.Column(db.String(120), nullable=False)
    is_admin = db.Column(db.Boolean, default=False)

class Profile(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    name = db.Column(db.String(100))
    department = db.Column(db.String(100))
    year = db.Column(db.String(20))
    skills = db.Column(db.Text) # JSON string of skills and levels
    projects = db.Column(db.Text)
    certifications = db.Column(db.Text)
    cgpa = db.Column(db.Float)
    interests = db.Column(db.Text)

class Assessment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    career_goal = db.Column(db.String(100))
    match_percentage = db.Column(db.Float)
    missing_skills = db.Column(db.Text) # JSON string

# Career Skills Data (Rule-based engine)
CAREER_SKILLS = {
    "Software Developer": ["Python", "Java", "Data Structures", "Algorithms", "SQL", "Git"],
    "Data Scientist": ["Python", "Statistics", "Machine Learning", "SQL", "Data Visualization", "Pandas"],
    "AI Engineer": ["Python", "Deep Learning", "Neural Networks", "TensorFlow", "PyTorch", "Mathematics"],
    "Cybersecurity Analyst": ["Networking", "Linux", "Ethical Hacking", "Cryptography", "Security Protocols", "Incident Response"],
    "Web Developer": ["HTML", "CSS", "JavaScript", "React", "Node.js", "SQL"],
    "Mobile App Developer": ["Kotlin", "Swift", "Flutter", "Mobile UI Design", "APIs", "Firebase"]
}

# Skill Gap Engine
def analyze_skill_gap(user_skills, target_career):
    required = set(CAREER_SKILLS.get(target_career, []))
    if not required:
        return 0, []
    
    # user_skills is expected to be a dict {skill_name: level}
    user_skill_names = set(user_skills.keys())
    
    matched = required.intersection(user_skill_names)
    missing = list(required - user_skill_names)
    
    match_pct = (len(matched) / len(required)) * 100
    
    return round(match_pct, 2), missing

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        user = User.query.filter_by(username=username, password=password).first()
        if user:
            session['user_id'] = user.id
            session['is_admin'] = user.is_admin
            return redirect(url_for('profile') if not user.is_admin else url_for('admin'))
        flash('Invalid credentials')
    return render_template('login.html')

@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        if User.query.filter_by(username=username).first():
            flash('Username already exists')
        else:
            new_user = User(username=username, password=password)
            db.session.add(new_user)
            db.session.commit()
            flash('Account created! Please login.')
            return redirect(url_for('login'))
    return render_template('signup.html')

@app.route('/profile', methods=['GET', 'POST'])
def profile():
    if 'user_id' not in session: return redirect(url_for('login'))
    if request.method == 'POST':
        # Collect profile data
        skills_raw = request.form.getlist('skills[]')
        levels_raw = request.form.getlist('levels[]')
        skills_dict = dict(zip(skills_raw, levels_raw))
        
        existing_profile = Profile.query.filter_by(user_id=session['user_id']).first()
        if existing_profile:
            existing_profile.name = request.form['name']
            existing_profile.department = request.form['department']
            existing_profile.year = request.form['year']
            existing_profile.skills = json.dumps(skills_dict)
            existing_profile.projects = request.form['projects']
            existing_profile.certifications = request.form['certifications']
            existing_profile.cgpa = float(request.form['cgpa'])
            existing_profile.interests = request.form['interests']
        else:
            new_profile = Profile(
                user_id=session['user_id'],
                name=request.form['name'],
                department=request.form['department'],
                year=request.form['year'],
                skills=json.dumps(skills_dict),
                projects=request.form['projects'],
                certifications=request.form['certifications'],
                cgpa=float(request.form['cgpa']),
                interests=request.form['interests']
            )
            db.session.add(new_profile)
        db.session.commit()
        return redirect(url_for('careers'))
    
    profile_data = Profile.query.filter_by(user_id=session['user_id']).first()
    return render_template('profile.html', profile=profile_data)

@app.route('/careers', methods=['GET', 'POST'])
def careers():
    if 'user_id' not in session: return redirect(url_for('login'))
    if request.method == 'POST':
        target_career = request.form['career']
        profile = Profile.query.filter_by(user_id=session['user_id']).first()
        if not profile: return redirect(url_for('profile'))
        
        user_skills = json.loads(profile.skills)
        match_pct, missing = analyze_skill_gap(user_skills, target_career)
        
        assessment = Assessment.query.filter_by(user_id=session['user_id']).first()
        if assessment:
            assessment.career_goal = target_career
            assessment.match_percentage = match_pct
            assessment.missing_skills = json.dumps(missing)
        else:
            new_assessment = Assessment(
                user_id=session['user_id'],
                career_goal=target_career,
                match_percentage=match_pct,
                missing_skills=json.dumps(missing)
            )
            db.session.add(new_assessment)
        db.session.commit()
        return redirect(url_for('dashboard'))
    
    return render_template('careers.html', careers=CAREER_SKILLS.keys())

@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session: return redirect(url_for('login'))
    assessment = Assessment.query.filter_by(user_id=session['user_id']).first()
    if not assessment: return redirect(url_for('careers'))
    
    missing_skills = json.loads(assessment.missing_skills)
    readiness = "Beginner"
    if assessment.match_percentage > 70: readiness = "Job Ready"
    elif assessment.match_percentage > 40: readiness = "Developing"
    
    return render_template('dashboard.html', assessment=assessment, missing=missing_skills, readiness=readiness)

@app.route('/roadmap')
def roadmap():
    if 'user_id' not in session: return redirect(url_for('login'))
    assessment = Assessment.query.filter_by(user_id=session['user_id']).first()
    if not assessment: return redirect(url_for('dashboard'))
    
    missing = json.loads(assessment.missing_skills)
    # Mock learning resources
    resources = {
        "Python": {"link": "https://www.coursera.org/specializations/python", "platform": "Coursera"},
        "SQL": {"link": "https://www.khanacademy.org/computing/computer-programming/sql", "platform": "Khan Academy"},
        "Machine Learning": {"link": "https://www.udemy.com/course/machinelearning/", "platform": "Udemy"},
        "React": {"link": "https://react.dev/learn", "platform": "Official Docs"},
        "Data Structures": {"link": "https://www.geeksforgeeks.org/data-structures/", "platform": "GeeksforGeeks"},
        "Git": {"link": "https://git-scm.com/doc", "platform": "Official Git"}
    }
    
    roadmap_data = []
    for skill in missing:
        res = resources.get(skill, {"link": "https://www.youtube.com/results?search_query=" + skill + "+tutorial", "platform": "YouTube"})
        roadmap_data.append({"skill": skill, "link": res['link'], "platform": res['platform']})
        
    return render_template('roadmap.html', roadmap=roadmap_data)

@app.route('/admin')
def admin():
    if not session.get('is_admin'): return redirect(url_for('index'))
    assessments = db.session.query(Assessment, Profile, User).join(Profile, Assessment.user_id == Profile.user_id).join(User, User.id == Assessment.user_id).all()
    
    # Simple stats
    stats = {}
    for career in CAREER_SKILLS.keys():
        count = Assessment.query.filter_by(career_goal=career).count()
        if count > 0: stats[career] = count
        
    return render_template('admin.html', assessments=assessments, stats=stats)

@app.route('/admin/download')
def download_csv():
    if not session.get('is_admin'): return redirect(url_for('index'))
    assessments = db.session.query(Assessment, Profile, User).join(Profile, Assessment.user_id == Profile.user_id).join(User, User.id == Assessment.user_id).all()
    
    si = StringIO()
    cw = csv.writer(si)
    cw.writerow(['Username', 'Name', 'Department', 'Career Goal', 'Match %', 'Readiness'])
    
    for a, p, u in assessments:
        readiness = "Beginner"
        if a.match_percentage > 70: readiness = "Job Ready"
        elif a.match_percentage > 40: readiness = "Developing"
        cw.writerow([u.username, p.name, p.department, a.career_goal, a.match_percentage, readiness])
    
    output = si.getvalue()
    return (output, 200, {
        "Content-Disposition": "attachment; filename=student_reports.csv",
        "Content-Type": "text/csv",
    })

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
        # Create default admin if not exists
        if not User.query.filter_by(username='admin').first():
            admin_user = User(username='admin', password='password123', is_admin=True)
            db.session.add(admin_user)
            db.session.commit()
    app.run(debug=True, port=5000)
