from flask import (
    Flask, render_template, request, jsonify, session,
    redirect, url_for, flash, send_from_directory
)
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import func  # For case-insensitive email queries
from sqlalchemy.orm import joinedload  # For eager loading relationships
from flask_cors import CORS  # Added for automated testing support
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename # [MODULE 2] Added for file uploads
from datetime import datetime, timedelta
import os
import secrets
from dotenv import load_dotenv
import json
from groq import Groq
import re
import random
from typing import List, Dict, Any, Optional
import difflib
import functools # [MODULE 6] For admin required decorator
import sys  # Added for debug logging

# [MODULE 2] Import PDF/Text processing libraries
# You will need to install these: pip install PyMuPDF requests beautifulsoup4
try:
    import fitz  # PyMuPDF
except ImportError:
    print("PyMuPDF (fitz) not installed. PDF processing will not work.")
    print("Please run: pip install PyMuPDF")
    fitz = None

try:
    import requests
    from bs4 import BeautifulSoup
    from urllib.parse import urlparse, urljoin
except ImportError:
    print("Web scraping libraries not installed. URL processing will not work.")
    print("Please run: pip install requests beautifulsoup4")
    requests = None
    BeautifulSoup = None

# [MODULE 2] Import NLP libraries for advanced text processing
try:
    import spacy
    from spacy.lang.en.stop_words import STOP_WORDS
    NLP_AVAILABLE = True
    # Try to load the English model, with fallback
    try:
        nlp_model = spacy.load("en_core_web_sm")
    except OSError:
        print("[NLP] Warning: spaCy English model not found. Run: python -m spacy download en_core_web_sm")
        print("[NLP] Falling back to basic NLP processing.")
        nlp_model = None
        NLP_AVAILABLE = False
except ImportError:
    print("[NLP] Warning: spaCy not installed. Advanced NLP features will be disabled.")
    print("[NLP] Install with: pip install spacy && python -m spacy download en_core_web_sm")
    NLP_AVAILABLE = False
    nlp_model = None

try:
    import nltk
    from nltk.tokenize import sent_tokenize, word_tokenize
    from nltk.corpus import stopwords
    from nltk.stem import WordNetLemmatizer
    NLTK_AVAILABLE = True
    # Download required NLTK data if not present
    try:
        nltk.data.find('tokenizers/punkt')
        nltk.data.find('corpora/stopwords')
        nltk.data.find('corpora/wordnet')
    except LookupError:
        print("[NLP] Downloading NLTK data...")
        try:
            nltk.download('punkt', quiet=True)
            nltk.download('stopwords', quiet=True)
            nltk.download('wordnet', quiet=True)
        except Exception as e:
            print(f"[NLP] Error downloading NLTK data: {e}")
            NLTK_AVAILABLE = False
except (ImportError, AttributeError) as e:
    # NLTK may fail to import due to Python 3.13 compatibility issues
    if 'formatargspec' in str(e) or 'inspect' in str(e):
        print("[NLP] Warning: NLTK is incompatible with Python 3.13. NLP features using NLTK will be disabled.")
        print("[NLP] Solution: Use Python 3.11 or 3.12, or wait for NLTK update. The app will continue with spaCy-only NLP features.")
    else:
        print("[NLP] Warning: NLTK not installed or failed to import. Some NLP features will be disabled.")
        print("[NLP] Install with: pip install nltk")
    NLTK_AVAILABLE = False
    # Set dummy functions to avoid NameError
    sent_tokenize = None
    word_tokenize = None
    stopwords = None
    WordNetLemmatizer = None

load_dotenv()

app = Flask(__name__)
app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'your-secret-key-here')
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///quiz.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# Session configuration for better reliability (kept for backward compatibility)
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['SESSION_COOKIE_SECURE'] = False  # Set to True in production with HTTPS
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=7)
app.config['SESSION_TYPE'] = 'filesystem'


# [MODULE 2] Config for file uploads
app.config['UPLOAD_FOLDER'] = 'uploads'
app.config['ALLOWED_EXTENSIONS'] = {'txt', 'pdf'}
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

# Enable CORS for automated testing (TestSprite, etc.)
CORS(app, supports_credentials=True, resources={
    r"/*": {
        "origins": ["http://localhost:5000", "http://127.0.0.1:5000"],
        "methods": ["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        "allow_headers": ["Content-Type", "Authorization"],
        "expose_headers": ["Content-Type"],
        "max_age": 3600
    }
})

db = SQLAlchemy(app)

# Debug logging helper
def debug_log(message, level="INFO"):
    """Helper function for consistent debug logging"""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{timestamp}][{level}] {message}", flush=True, file=sys.stderr if level == "ERROR" else sys.stdout)

def get_groq_client():
    api_key = os.getenv('GROQ_API_KEY')
    # This check ensures the key is not None AND is not the placeholder
    if not api_key or api_key == 'your_groq_api_key here' or 'your-key-here' in api_key.lower():
         raise ValueError("GROQ_API_KEY not set correctly. Please create/check the .env file with your real Groq API key.")
    return Groq(api_key=api_key)

# --- Database Models ---

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_admin = db.Column(db.Boolean, default=False, nullable=False) # [MODULE 6] Admin flag

    quiz_attempts = db.relationship('QuizAttempt', backref='user', lazy=True)
    profile = db.relationship('Profile', backref='user', uselist=False, lazy=True) # [MODULE 1]
    materials = db.relationship('LearningMaterial', backref='user', lazy=True) # [MODULE 2]
    feedback = db.relationship('QuestionFeedback', backref='user', lazy=True) # [MODULE 6]


class QuizAttempt(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    topic = db.Column(db.String(100), nullable=False)
    score = db.Column(db.Integer, nullable=False)
    total_questions = db.Column(db.Integer, nullable=False)
    completed_at = db.Column(db.DateTime, default=datetime.utcnow)

    # [MODULE 1] Link to profile history
    answers = db.relationship('QuizAnswer', backref='attempt', lazy=True, cascade="all, delete-orphan")


class QuizAnswer(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    attempt_id = db.Column(db.Integer, db.ForeignKey('quiz_attempt.id'), nullable=False)
    question_text = db.Column(db.Text, nullable=False)
    question_type = db.Column(db.String(32), nullable=False)
    options_json = db.Column(db.Text, nullable=True)  # JSON-serialized list for MCQs
    correct_answer_json = db.Column(db.Text, nullable=True)
    user_answer_json = db.Column(db.Text, nullable=True)
    is_correct = db.Column(db.Boolean, default=False)
    explanation = db.Column(db.Text, nullable=True)
    time_spent_seconds = db.Column(db.Integer, default=0)
    extra_credit = db.Column(db.Boolean, default=False)  # NEW: extra credit assigned flag

# [MODULE 1] New Profile Model
class Profile(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), unique=True, nullable=False)
    subjects_of_interest = db.Column(db.Text, nullable=True) # Stored as comma-separated string
    preferred_difficulty = db.Column(db.String(20), default='medium')

    # performance_history is derived from QuizAttempt and QuizAnswer models

# [MODULE 2] New LearningMaterial Model
class LearningMaterial(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    content = db.Column(db.Text, nullable=False) # The extracted text content
    material_type = db.Column(db.String(20), nullable=False) # 'pdf', 'url', 'text'
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

# [MODULE 6] New QuestionFeedback Model
class QuestionFeedback(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True) # Nullable if anonymous
    question_text = db.Column(db.Text, nullable=False)
    feedback_text = db.Column(db.Text, nullable=False)
    is_flagged = db.Column(db.Boolean, default=False) # e.g., "inappropriate/wrong"
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_resolved = db.Column(db.Boolean, default=False)
    answer_id = db.Column(db.Integer, db.ForeignKey('quiz_answer.id'), nullable=True)  # Newly added field: link feedback to the specific answer
    answer = db.relationship('QuizAnswer', backref='feedback_items', lazy=True)  # Relationship to QuizAnswer

# [MODULE 7] New Leaderboard Model
class Leaderboard(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), unique=True, nullable=False)
    total_score = db.Column(db.Integer, default=0)
    total_quizzes = db.Column(db.Integer, default=0)
    last_updated = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Relationship
    user = db.relationship('User', backref=db.backref('leaderboard_entry', uselist=False, lazy=True))

# [MODULE 8] Scheduled Quiz Models
class ScheduledQuiz(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=True)
    subject = db.Column(db.String(100), nullable=False, default='General')  # Subject/Topic for ranking
    material_id = db.Column(db.Integer, db.ForeignKey('learning_material.id'), nullable=True)  # Link to learning material
    created_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    start_time = db.Column(db.DateTime, nullable=False)
    end_time = db.Column(db.DateTime, nullable=False)
    duration_minutes = db.Column(db.Integer, default=30)  # Time limit per attempt
    max_attempts = db.Column(db.Integer, default=1)  # Number of attempts allowed
    is_published = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    material = db.relationship('LearningMaterial', backref='scheduled_quizzes')
    creator = db.relationship('User', backref='created_quizzes', foreign_keys=[created_by])
    questions = db.relationship('QuizQuestion', backref='quiz', lazy=True, cascade="all, delete-orphan")
    attempts = db.relationship('ScheduledQuizAttempt', backref='quiz', lazy=True, cascade="all, delete-orphan")

# Subject-based Leaderboard Model
class SubjectLeaderboard(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    subject = db.Column(db.String(100), nullable=False)  # Subject/Topic name
    total_score = db.Column(db.Integer, default=0)
    total_quizzes = db.Column(db.Integer, default=0)
    last_updated = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Unique constraint: one entry per user per subject
    __table_args__ = (db.UniqueConstraint('user_id', 'subject', name='unique_user_subject'),)
    
    # Relationship
    user = db.relationship('User', backref='subject_leaderboard_entries')

class QuizQuestion(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    quiz_id = db.Column(db.Integer, db.ForeignKey('scheduled_quiz.id'), nullable=False)
    question_text = db.Column(db.Text, nullable=False)
    question_type = db.Column(db.String(32), nullable=False)  # mcq_single, mcq_multiple, true_false, short_answer
    options_json = db.Column(db.Text, nullable=True)  # JSON array for MCQ options
    correct_answer_json = db.Column(db.Text, nullable=False)  # JSON for correct answer
    explanation = db.Column(db.Text, nullable=True)
    difficulty = db.Column(db.String(20), default='medium')  # easy, medium, hard
    points = db.Column(db.Integer, default=1)  # Points for this question
    order_index = db.Column(db.Integer, default=0)  # Order in quiz
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class ScheduledQuizAttempt(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    quiz_id = db.Column(db.Integer, db.ForeignKey('scheduled_quiz.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    started_at = db.Column(db.DateTime, default=datetime.utcnow)
    submitted_at = db.Column(db.DateTime, nullable=True)
    score = db.Column(db.Integer, default=0)
    total_points = db.Column(db.Integer, default=0)
    is_completed = db.Column(db.Boolean, default=False)
    time_taken_seconds = db.Column(db.Integer, default=0)
    
    # Relationships
    user = db.relationship('User', backref='scheduled_attempts')
    answers = db.relationship('ScheduledQuizAnswer', backref='attempt', lazy=True, cascade="all, delete-orphan")

class ScheduledQuizAnswer(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    attempt_id = db.Column(db.Integer, db.ForeignKey('scheduled_quiz_attempt.id'), nullable=False)
    question_id = db.Column(db.Integer, db.ForeignKey('quiz_question.id'), nullable=False)
    user_answer_json = db.Column(db.Text, nullable=True)
    is_correct = db.Column(db.Boolean, default=False)
    points_earned = db.Column(db.Integer, default=0)
    answered_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Relationships
    question = db.relationship('QuizQuestion', backref='student_answers')

# [MODULE 9] Contest System Models
class Contest(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=True)
    material_id = db.Column(db.Integer, db.ForeignKey('learning_material.id'), nullable=False)
    created_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    start_time = db.Column(db.DateTime, nullable=False)
    end_time = db.Column(db.DateTime, nullable=False)
    duration_minutes = db.Column(db.Integer, nullable=False)  # Contest duration in minutes
    difficulty = db.Column(db.String(20), default='medium')  # easy, medium, hard
    total_questions = db.Column(db.Integer, nullable=False)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Relationships
    material = db.relationship('LearningMaterial', backref='contests')
    creator = db.relationship('User', backref='created_contests', foreign_keys=[created_by])
    questions = db.relationship('ContestQuestion', backref='contest', lazy=True, cascade="all, delete-orphan")
    attempts = db.relationship('ContestAttempt', backref='contest', lazy=True, cascade="all, delete-orphan")
    leaderboard_entries = db.relationship('ContestLeaderboard', backref='contest', lazy=True, cascade="all, delete-orphan")

class ContestQuestion(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    contest_id = db.Column(db.Integer, db.ForeignKey('contest.id'), nullable=False)
    question_text = db.Column(db.Text, nullable=False)
    question_type = db.Column(db.String(32), nullable=False)  # mcq_single, mcq_multiple, true_false, short_answer, fill_in_the_blank
    options_json = db.Column(db.Text, nullable=True)  # JSON array for MCQ options
    correct_answer_json = db.Column(db.Text, nullable=False)  # JSON for correct answer
    explanation = db.Column(db.Text, nullable=True)
    difficulty = db.Column(db.String(20), default='medium')
    points = db.Column(db.Integer, default=1)
    order_index = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class ContestAttempt(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    contest_id = db.Column(db.Integer, db.ForeignKey('contest.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    started_at = db.Column(db.DateTime, default=datetime.utcnow)
    submitted_at = db.Column(db.DateTime, nullable=True)
    score = db.Column(db.Integer, default=0)
    total_points = db.Column(db.Integer, default=0)
    time_taken_seconds = db.Column(db.Integer, default=0)  # Time taken in seconds
    is_completed = db.Column(db.Boolean, default=False)
    
    # Relationships
    user = db.relationship('User', backref='contest_attempts')
    answers = db.relationship('ContestAnswer', backref='attempt', lazy=True, cascade="all, delete-orphan")

class ContestAnswer(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    attempt_id = db.Column(db.Integer, db.ForeignKey('contest_attempt.id'), nullable=False)
    question_id = db.Column(db.Integer, db.ForeignKey('contest_question.id'), nullable=False)
    user_answer_json = db.Column(db.Text, nullable=True)
    is_correct = db.Column(db.Boolean, default=False)
    points_earned = db.Column(db.Integer, default=0)
    answered_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Relationships
    question = db.relationship('ContestQuestion', backref='answers')

class ContestLeaderboard(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    contest_id = db.Column(db.Integer, db.ForeignKey('contest.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    rank = db.Column(db.Integer, nullable=False)
    score = db.Column(db.Integer, default=0)
    time_taken_seconds = db.Column(db.Integer, default=0)
    attempt_id = db.Column(db.Integer, db.ForeignKey('contest_attempt.id'), nullable=False)
    last_updated = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Unique constraint: one entry per user per contest
    __table_args__ = (db.UniqueConstraint('contest_id', 'user_id', name='unique_contest_user'),)
    
    # Relationships
    user = db.relationship('User', backref='contest_leaderboard_entries')
    attempt = db.relationship('ContestAttempt', backref='leaderboard_entry')

# Create tables
with app.app_context():
    db.create_all()

# --- Helper Functions ---

def update_leaderboard(user_id, quiz_score):
    """Update or create leaderboard entry for a user after quiz completion"""
    try:
        leaderboard_entry = Leaderboard.query.filter_by(user_id=user_id).first()
        
        if leaderboard_entry:
            # Update existing entry
            leaderboard_entry.total_score += quiz_score
            leaderboard_entry.total_quizzes += 1
            leaderboard_entry.last_updated = datetime.utcnow()
        else:
            # Create new entry
            leaderboard_entry = Leaderboard(
                user_id=user_id,
                total_score=quiz_score,
                total_quizzes=1,
                last_updated=datetime.utcnow()
            )
            db.session.add(leaderboard_entry)
        
        db.session.commit()
        print(f"[LEADERBOARD] Updated user {user_id}: +{quiz_score} points, Total: {leaderboard_entry.total_score}")
        return True
    except Exception as e:
        print(f"[LEADERBOARD][ERROR] Failed to update leaderboard for user {user_id}: {e}")
        db.session.rollback()
        return False

# [MODULE 9] Contest Helper Functions
def update_contest_leaderboard(contest_id: int):
    """Update contest leaderboard rankings based on score and time taken"""
    try:
        # Get all completed attempts for this contest
        attempts = ContestAttempt.query.filter_by(
            contest_id=contest_id,
            is_completed=True
        ).order_by(
            ContestAttempt.score.desc(),  # Higher score first
            ContestAttempt.time_taken_seconds.asc()  # Lower time first (tie-breaker)
        ).all()
        
        # Delete existing leaderboard entries for this contest
        ContestLeaderboard.query.filter_by(contest_id=contest_id).delete()
        
        # Create new leaderboard entries
        rank = 1
        for attempt in attempts:
            leaderboard_entry = ContestLeaderboard(
                contest_id=contest_id,
                user_id=attempt.user_id,
                rank=rank,
                score=attempt.score,
                time_taken_seconds=attempt.time_taken_seconds,
                attempt_id=attempt.id
            )
            db.session.add(leaderboard_entry)
            rank += 1
        
        db.session.commit()
        print(f"[CONTEST] Updated leaderboard for contest {contest_id}: {rank-1} entries")
        return True
    except Exception as e:
        print(f"[CONTEST][ERROR] Failed to update contest leaderboard: {e}")
        db.session.rollback()
        return False

def generate_scheduled_quiz_questions(quiz_id: int, material_id: int, num_questions: int, difficulty: str):
    """Generate questions for a scheduled quiz using the existing quiz generation logic"""
    try:
        material = LearningMaterial.query.get(material_id)
        if not material:
            return False, "Material not found"
        
        context_text = material.content
        topic = material.title
        
        # Use NLP to optimize context if needed
        if len(context_text) > 10000:
            if NLP_AVAILABLE or NLTK_AVAILABLE:
                context_text = summarize_text(context_text, max_sentences=20)
            else:
                context_text = context_text[:10000] + "..."
        elif len(context_text) > 5000:
            if NLP_AVAILABLE or NLTK_AVAILABLE:
                chunks = smart_text_chunking(context_text, max_chunk_size=3000, overlap=200)
                if chunks and len(chunks) > 0:
                    context_text = chunks[0]
                else:
                    context_text = context_text[:5000]
            else:
                context_text = context_text[:5000]
        
        # Get Groq client
        groq_client = get_groq_client()
        
        # Generate questions
        distribution = choose_type_distribution(num_questions)
        prompt = build_prompt(topic, num_questions, difficulty, distribution, context_text)
        
        response = groq_client.chat.completions.create(
            model="llama-3.1-8b-instant",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.5,
            max_tokens=4096,
        )
        
        if not response.choices or len(response.choices) == 0:
            return False, "AI service returned empty response"
        
        content = response.choices[0].message.content or ""
        items = extract_json_array(content)
        
        if items is None:
            return False, "Failed to parse quiz data from AI"
        
        cleaned = sanitize_items(items)
        all_items = dedupe_by_question(cleaned)
        
        if len(all_items) < min(5, num_questions):
            return False, f"Generated too few valid questions ({len(all_items)})"
        
        # Trim if we got more than requested
        if len(all_items) > num_questions:
            all_items = all_items[:num_questions]
        
        # Save questions to database
        for idx, item in enumerate(all_items):
            question = QuizQuestion(
                quiz_id=quiz_id,
                question_text=item.get('question', ''),
                question_type=item.get('question_type', 'mcq_single'),  # Fixed: use question_type not type
                options_json=json.dumps(item.get('options', [])) if item.get('options') else None,
                correct_answer_json=json.dumps(item.get('correct_answer', '')),
                explanation=item.get('explanation', ''),
                difficulty=item.get('difficulty_level', difficulty) or item.get('difficulty', difficulty),  # Support both field names
                points=1,
                order_index=idx
            )
            db.session.add(question)
        
        db.session.commit()
        print(f"[SCHEDULED_QUIZ] Generated {len(all_items)} questions for quiz {quiz_id}")
        return True, f"Generated {len(all_items)} questions successfully"
        
    except ValueError as ve:
        return False, str(ve)
    except Exception as e:
        print(f"[SCHEDULED_QUIZ][ERROR] Error generating quiz questions: {e}")
        import traceback
        traceback.print_exc()
        db.session.rollback()
        return False, f"Error generating questions: {str(e)}"

def generate_contest_questions(contest_id: int, material_id: int, num_questions: int, difficulty: str):
    """Generate questions for a contest using the existing quiz generation logic"""
    try:
        material = LearningMaterial.query.get(material_id)
        if not material:
            return False, "Material not found"
        
        context_text = material.content
        topic = material.title
        
        # Use NLP to optimize context if needed
        if len(context_text) > 10000:
            if NLP_AVAILABLE or NLTK_AVAILABLE:
                context_text = summarize_text(context_text, max_sentences=20)
            else:
                context_text = context_text[:10000] + "..."
        elif len(context_text) > 5000:
            if NLP_AVAILABLE or NLTK_AVAILABLE:
                chunks = smart_text_chunking(context_text, max_chunk_size=3000, overlap=200)
                if chunks and len(chunks) > 0:
                    context_text = chunks[0]
                else:
                    context_text = context_text[:5000]
            else:
                context_text = context_text[:5000]
        
        # Get Groq client
        groq_client = get_groq_client()
        
        # Generate questions
        distribution = choose_type_distribution(num_questions)
        prompt = build_prompt(topic, num_questions, difficulty, distribution, context_text)
        
        response = groq_client.chat.completions.create(
            model="llama-3.1-8b-instant",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.5,
            max_tokens=4096,
        )
        
        if not response.choices or len(response.choices) == 0:
            return False, "AI service returned empty response"
        
        content = response.choices[0].message.content or ""
        items = extract_json_array(content)
        
        if items is None:
            return False, "Failed to parse quiz data from AI"
        
        cleaned = sanitize_items(items)
        all_items = dedupe_by_question(cleaned)
        
        if len(all_items) < min(5, num_questions):
            return False, f"Generated too few valid questions ({len(all_items)})"
        
        # Trim if we got more than requested
        if len(all_items) > num_questions:
            all_items = all_items[:num_questions]
        
        # Save questions to database
        for idx, item in enumerate(all_items):
            question = ContestQuestion(
                contest_id=contest_id,
                question_text=item.get('question', ''),
                question_type=item.get('question_type', 'mcq_single'),  # Fixed: use question_type not type
                options_json=json.dumps(item.get('options', [])) if item.get('options') else None,
                correct_answer_json=json.dumps(item.get('correct_answer', '')),
                explanation=item.get('explanation', ''),
                difficulty=item.get('difficulty_level', difficulty) or item.get('difficulty', difficulty),  # Support both field names
                points=1,
                order_index=idx
            )
            db.session.add(question)
        
        db.session.commit()
        print(f"[CONTEST] Generated {len(all_items)} questions for contest {contest_id}")
        return True, f"Generated {len(all_items)} questions successfully"
        
    except ValueError as ve:
        return False, str(ve)
    except Exception as e:
        print(f"[CONTEST][ERROR] Error generating contest questions: {e}")
        import traceback
        traceback.print_exc()
        db.session.rollback()
        return False, f"Error generating questions: {str(e)}"

def update_subject_leaderboard(user_id, subject, quiz_score):
    """Update or create subject-based leaderboard entry for a user"""
    try:
        subject = subject.strip() if subject else 'General'
        leaderboard_entry = SubjectLeaderboard.query.filter_by(
            user_id=user_id,
            subject=subject
        ).first()
        
        if leaderboard_entry:
            # Update existing entry
            leaderboard_entry.total_score += quiz_score
            leaderboard_entry.total_quizzes += 1
            leaderboard_entry.last_updated = datetime.utcnow()
        else:
            # Create new entry
            leaderboard_entry = SubjectLeaderboard(
                user_id=user_id,
                subject=subject,
                total_score=quiz_score,
                total_quizzes=1,
                last_updated=datetime.utcnow()
            )
            db.session.add(leaderboard_entry)
        
        db.session.commit()
        print(f"[SUBJECT_LEADERBOARD] Updated user {user_id} for subject '{subject}': +{quiz_score} points, Total: {leaderboard_entry.total_score}")
        return True
    except Exception as e:
        print(f"[SUBJECT_LEADERBOARD][ERROR] Failed to update subject leaderboard for user {user_id}, subject '{subject}': {e}")
        db.session.rollback()
        return False

def calculate_difficulty_score(difficulty):
    """Calculate points based on question difficulty (supports both Bloom's taxonomy and basic difficulty)"""
    # Bloom's Taxonomy levels (higher cognitive levels = more points)
    bloom_map = {
        'remember': 1,      # Remembering facts, terms, basic concepts
        'understand': 2,    # Understanding meaning, interpretation
        'apply': 3,         # Applying knowledge in new situations
        'analyze': 4,       # Breaking down complex information
        'evaluate': 5,      # Making judgments, critiquing
        'create': 6         # Creating new solutions, synthesizing
    }
    
    # Basic difficulty levels (backward compatibility)
    basic_map = {
        'easy': 1,
        'medium': 2,
        'hard': 3
    }
    
    difficulty_lower = str(difficulty).lower()
    
    # Check Bloom's taxonomy first
    if difficulty_lower in bloom_map:
        return bloom_map[difficulty_lower]
    
    # Check basic difficulty
    if difficulty_lower in basic_map:
        return basic_map[difficulty_lower]
    
    # Default to medium/understand level (2 points)
    return 2

def calculate_max_weighted_score_from_attempt(attempt):
    """Calculate maximum possible weighted score for an attempt from its answers
    
    This function estimates the max weighted score by:
    1. If we have answers, estimate based on score patterns
    2. Otherwise, use a reasonable default (medium difficulty average)
    
    For new attempts, max_weighted_score is calculated during save_attempt.
    For old attempts, we estimate based on the score vs question count ratio.
    """
    try:
        if not attempt.answers:
            # No answers available, use default estimate
            return attempt.total_questions * 2  # Assume medium difficulty average
        
        # Estimate based on score pattern
        # If score is close to total_questions, likely all easy (1pt each)
        # If score is ~2x total_questions, likely all medium (2pt each)
        # If score is ~3x total_questions, likely all hard (3pt each)
        # For mixed, use a weighted average
        if attempt.total_questions > 0:
            avg_points_per_question = attempt.score / attempt.total_questions if attempt.total_questions > 0 else 0
            # If score > 0, we can estimate based on the ratio
            # But we need to know the max possible, not the earned score
            # So we'll use a heuristic: if score suggests high difficulty, assume harder questions
            if avg_points_per_question >= 2.5:
                # Likely has hard questions, estimate higher
                return attempt.total_questions * 2.5  # Mixed with some hard
            elif avg_points_per_question >= 1.5:
                # Likely medium mix
                return attempt.total_questions * 2  # Medium average
            else:
                # Likely easy or low score
                return attempt.total_questions * 1.5  # Mixed easy/medium
        
        # Default fallback
        return attempt.total_questions * 2  # Medium difficulty average
    except Exception as e:
        print(f"[SCORING][ERROR] Error calculating max weighted score: {e}")
        # Fallback: assume all questions are medium difficulty
        return attempt.total_questions * 2 if attempt.total_questions > 0 else 0

def get_quiz_status(quiz):
    """Determine the status of a scheduled quiz (upcoming, active, expired)"""
    now = datetime.utcnow()
    
    if not quiz.is_published:
        return 'draft'
    elif now < quiz.start_time:
        return 'upcoming'
    elif now > quiz.end_time:
        return 'expired'
    else:
        return 'active'

def get_time_remaining(target_time):
    """Get time remaining until target time in human-readable format"""
    now = datetime.utcnow()
    if target_time < now:
        return "Expired"
    
    delta = target_time - now
    days = delta.days
    hours, remainder = divmod(delta.seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    
    if days > 0:
        return f"{days}d {hours}h"
    elif hours > 0:
        return f"{hours}h {minutes}m"
    elif minutes > 0:
        return f"{minutes}m {seconds}s"
    else:
        return f"{seconds}s"

def can_user_attempt_quiz(quiz, user_id):
    """Check if user can attempt a quiz"""
    # Check if quiz is active
    status = get_quiz_status(quiz)
    if status != 'active':
        return False, f"Quiz is {status}"
    
    # Check number of attempts
    attempts_count = ScheduledQuizAttempt.query.filter_by(
        quiz_id=quiz.id,
        user_id=user_id,
        is_completed=True
    ).count()
    
    if attempts_count >= quiz.max_attempts:
        return False, f"Maximum attempts ({quiz.max_attempts}) reached"
    
    # Check for incomplete attempt
    incomplete_attempt = ScheduledQuizAttempt.query.filter_by(
        quiz_id=quiz.id,
        user_id=user_id,
        is_completed=False
    ).first()
    
    if incomplete_attempt:
        return True, "Continue incomplete attempt"
    
    return True, "Can start new attempt"

# --- Decorators ---
# Helper function to get current user from session
def get_current_user():
    """Get current user from session. Returns None if not authenticated."""
    if 'user_id' in session:
        try:
            return User.query.get(session['user_id'])
        except Exception as e:
            debug_log(f"Error getting current user from session: {e}", "ERROR")
    return None

def get_current_user_id():
    """Get current user ID from session. Returns None if not authenticated."""
    if 'user_id' in session:
        return session['user_id']
    return None

def login_required(f):
    """A decorator to ensure the user is logged in. Uses session-based authentication."""
    @functools.wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            if request.is_json or request.path.startswith('/api/'):
                return jsonify({'success': False, 'message': 'Authentication required. Please log in.'}), 401
            flash('Please log in to access this page.', 'warning')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

def admin_required(f): # [MODULE 6]
    """A decorator to ensure the user is an admin. Uses session-based authentication."""
    @functools.wraps(f)
    def decorated_function(*args, **kwargs):
        # Check authentication
        if 'user_id' not in session:
            is_json_request = request.is_json or (request.content_type and 'application/json' in request.content_type) or request.path.startswith('/api/') or request.path.startswith('/admin/')
            if is_json_request:
                return jsonify({'success': False, 'message': 'Authentication required. Please log in.'}), 401
            flash('Please log in to access this page.', 'warning')
            return redirect(url_for('login'))
        
        # Get user from session
        try:
            user = User.query.get(session['user_id'])
        except Exception:
            user = None
        
        if not user:
            is_json_request = request.is_json or (request.content_type and 'application/json' in request.content_type) or request.path.startswith('/api/') or request.path.startswith('/admin/')
            if is_json_request:
                return jsonify({'success': False, 'message': 'User not found. Please log in again.'}), 401
            flash('User not found. Please log in again.', 'warning')
            return redirect(url_for('login'))

        # Check admin status
        if not user.is_admin:
            if request.is_json or request.path.startswith('/api/'):
                return jsonify({'success': False, 'message': 'You do not have permission to access this resource.'}), 403
            flash('You do not have permission to access this page.', 'danger')
            return redirect(url_for('index'))
        
        return f(*args, **kwargs)
    return decorated_function

# --- Routes ---

@app.route('/health')
def health_check():
    """Health check endpoint for monitoring and automated testing"""
    try:
        # Check database connection (using text() for SQL queries as per SQLAlchemy 2.0)
        from sqlalchemy import text
        db.session.execute(text('SELECT 1'))
        db_status = "healthy"
    except Exception as e:
        db_status = f"unhealthy: {str(e)}"
    
    return jsonify({
        'status': 'ok',
        'timestamp': datetime.utcnow().isoformat(),
        'database': db_status,
        'version': '1.0.0'
    }), 200

@app.route('/')
@login_required
def index():
    # User is already confirmed to be in session by @login_required
    return render_template('index.html', username=session.get('username'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    debug_log("=== LOGIN ROUTE ACCESSED ===")
    
    if 'user_id' in session:
        debug_log(f"User already logged in: {session.get('user_id')}")
        # Redirect based on role
        user = User.query.get(session['user_id'])
        if user and user.is_admin:
            return redirect(url_for('admin_dashboard'))
        return redirect(url_for('index'))
        
    if request.method == 'POST':
        try:
            debug_log(f"Login POST request received")
            debug_log(f"Content-Type: {request.content_type}")
            debug_log(f"Request headers: {dict(request.headers)}")
            
            # Try to parse JSON data
            data = request.get_json(silent=True)
            
            if not data:
                debug_log("ERROR: No JSON data received or invalid JSON format", "ERROR")
                debug_log(f"Raw data: {request.get_data()}", "ERROR")
                return jsonify({
                    'success': False, 
                    'message': 'Invalid request format. Expected JSON data.'
                }), 400
            
            debug_log(f"Parsed login data - Email: {data.get('email')}, Has password: {bool(data.get('password'))}")
            
            # Validate input data
            if not data.get('email') or not data.get('password'):
                debug_log("ERROR: Missing email or password", "ERROR")
                return jsonify({
                    'success': False, 
                    'message': 'Email and password are required'
                }), 400
            
            # Query user - normalize email to lowercase for case-insensitive matching
            email = data['email'].strip().lower()
            debug_log(f"Querying user with normalized email: {email}")
            # Use func.lower() to ensure case-insensitive matching even if DB has mixed case
            user = User.query.filter(func.lower(User.email) == email).first()

            # Check if user exists
            if not user:
                debug_log(f"ERROR: User not found with email: {email}", "ERROR")
                return jsonify({
                    'success': False, 
                    'message': 'Invalid email or password'
                }), 401
            
            debug_log(f"User found: ID={user.id}, Username={user.username}, IsAdmin={user.is_admin}")
            debug_log(f"Stored password hash (first 30 chars): {user.password[:30]}...")
            
            # Check password
            password_valid = check_password_hash(user.password, data['password'])
            debug_log(f"Password validation result: {password_valid}")
            
            if not password_valid:
                debug_log(f"ERROR: Password mismatch for user {email}", "ERROR")
                return jsonify({
                    'success': False, 
                    'message': 'Invalid email or password'
                }), 401
                
            # Login successful - set session
            session.clear()  # Clear any existing session data
            session['user_id'] = user.id
            session['username'] = user.username
            session['is_admin'] = user.is_admin
            session.permanent = True
            
            debug_log(f"SUCCESS: User {user.id} ({user.username}) logged in successfully (admin={user.is_admin})")
            
            # [MODULE 6] Role-based response with redirect URL
            redirect_url = url_for('admin_dashboard') if user.is_admin else url_for('index')
            
            response_data = {
                'success': True, 
                'message': 'Login successful',
                'is_admin': user.is_admin,
                'redirect_url': redirect_url,
                'user': {
                    'id': user.id,
                    'username': user.username,
                    'email': user.email,
                    'is_admin': user.is_admin
                }
            }
            debug_log(f"Sending response: {response_data}")
            
            return jsonify(response_data), 200
            
        except Exception as e:
            debug_log(f"ERROR: Exception in login: {str(e)}", "ERROR")
            import traceback
            traceback.print_exc()
            return jsonify({
                'success': False,
                'message': f'Login error: {str(e)}'
            }), 500

    # GET request - render login page
    debug_log("Rendering login page")
    return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    debug_log("=== REGISTER ROUTE ACCESSED ===")
    
    if 'user_id' in session:
        debug_log(f"User already logged in: {session.get('user_id')}, redirecting")
        return redirect(url_for('index'))
        
    if request.method == 'POST':
        try:
            debug_log("Registration POST request received")
            debug_log(f"Content-Type: {request.content_type}")
            debug_log(f"Request headers: {dict(request.headers)}")
            
            # Try to parse JSON data
            data = request.get_json(silent=True)
            
            if not data:
                debug_log("ERROR: No JSON data received or invalid JSON format", "ERROR")
                debug_log(f"Raw data: {request.get_data()}", "ERROR")
                return jsonify({
                    'success': False, 
                    'message': 'Invalid request format. Expected JSON data.'
                }), 400
            
            debug_log(f"Parsed registration data - Username: {data.get('username')}, Email: {data.get('email')}, Role: {data.get('role', 'user')}")
            
            # Validate required fields
            if not data.get('username') or not data.get('email') or not data.get('password'):
                debug_log("ERROR: Missing required fields", "ERROR")
                return jsonify({
                    'success': False, 
                    'message': 'All fields (username, email, password) are required'
                }), 400

            # Normalize email
            email = data['email'].strip().lower()
            username = data['username'].strip()
            
            debug_log(f"Normalized - Username: {username}, Email: {email}")
            
            # Check for existing user
            existing_email = User.query.filter_by(email=email).first()
            if existing_email:
                debug_log(f"ERROR: Email already exists: {email}", "ERROR")
                return jsonify({
                    'success': False, 
                    'message': 'Email already exists'
                }), 400

            existing_username = User.query.filter_by(username=username).first()
            if existing_username:
                debug_log(f"ERROR: Username already exists: {username}", "ERROR")
                return jsonify({
                    'success': False, 
                    'message': 'Username already exists'
                }), 400

            # Hash password
            debug_log("Hashing password...")
            hashed_password = generate_password_hash(data['password'], method='pbkdf2:sha256')
            debug_log(f"Password hashed successfully (first 30 chars): {hashed_password[:30]}...")
            
            # [MODULE 6] Role-based registration - user can select their role
            # Get role from request data, default to 'user' if not provided
            role = data.get('role', 'user')
            is_admin = (role == 'admin')
            debug_log(f"Role: {role}, Is Admin: {is_admin}")
            
            # [MODULE 6] Verify admin access code if registering as admin
            if is_admin:
                admin_access_code = os.getenv('ADMIN_ACCESS_CODE', 'admin2025')
                provided_code = data.get('admin_code', '')
                debug_log(f"Admin registration - Code provided: {bool(provided_code)}")
                
                if provided_code != admin_access_code:
                    debug_log("ERROR: Invalid admin access code", "ERROR")
                    return jsonify({
                        'success': False, 
                        'message': 'Invalid admin access code. Please contact your organization for the correct code.'
                    }), 403
                
                debug_log("Admin access code validated successfully")

            # Create new user
            debug_log("Creating new user...")
            new_user = User(
                username=username,
                email=email,
                password=hashed_password,
                is_admin=is_admin
            )

            db.session.add(new_user)
            db.session.flush()  # Get user ID without full commit
            user_id = new_user.id
            debug_log(f"User created with ID: {user_id}")
            
            # [MODULE 1] Create a default profile for the new user
            debug_log("Creating user profile...")
            new_profile = Profile(user_id=user_id, preferred_difficulty='medium')
            db.session.add(new_profile)
            
            # Commit both user and profile together
            debug_log("Committing to database...")
            db.session.commit()
            debug_log("Database commit successful")
            
            # Verify user was saved
            saved_user = User.query.get(user_id)
            if not saved_user:
                debug_log("ERROR: User not found after commit", "ERROR")
                raise Exception("User not saved to database")

            debug_log(f"SUCCESS: User {user_id} ({username}) registered successfully (admin={is_admin})")
            
            # Automatically log in the user after successful registration - set session
            session.clear()  # Clear any existing session data
            session['user_id'] = user_id
            session['username'] = username
            session['is_admin'] = is_admin
            session.permanent = True
            debug_log(f"User automatically logged in. Session set: {dict(session)}")
            
            # [MODULE 6] Role-based registration success message and redirect URL
            role_message = 'administrator' if is_admin else 'user'
            redirect_url = url_for('admin_dashboard') if is_admin else url_for('index')
            
            response_data = {
                'success': True, 
                'message': f'Registration successful! Your account has been created as {role_message}.',
                'user_id': user_id,
                'username': username,
                'is_admin': is_admin,
                'redirect_url': redirect_url,
                'user': {
                    'id': user_id,
                    'username': username,
                    'email': email,
                    'is_admin': is_admin
                }
            }
            debug_log(f"Sending response: {response_data}")
            
            return jsonify(response_data), 201
            
        except Exception as e:
            db.session.rollback()
            debug_log(f"ERROR: Registration failed: {str(e)}", "ERROR")
            import traceback
            traceback.print_exc()
            return jsonify({
                'success': False, 
                'message': f'Registration failed: {str(e)}'
            }), 500

    # GET request - render registration page
    debug_log("Rendering registration page")
    return render_template('register.html')



@app.route('/logout')
def logout():
    # Clear session
    session.clear()
    
    flash('You have been logged out.', 'success')
    return redirect(url_for('login'))

@app.route('/forgot-password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        data = request.get_json()
        email = data.get('email')

        if not email:
            return jsonify({'success': False, 'message': 'Email is required'}), 400

        user = User.query.filter_by(email=email).first()
        if not user:
            # Note: Don't reveal if an email exists or not for security
            return jsonify({'success': True, 'message': 'If an account exists with that email, a reset link simulation is triggered.'})

        # In a real app, send email with token.
        # For this demo, we'll just pass the user_id (INSECURE)
        flash('Password reset email sent (simulation). Please check your inbox.', 'info')
        # This user_id passing is insecure, only for demonstration.
        return jsonify({'success': True, 'message': 'Simulating reset link generation. Redirecting...', 'user_id': user.id})

    return render_template('forgot-password.html')

@app.route('/reset-password', methods=['GET', 'POST'])
def reset_password():
    # In a real app, this route would be /reset-password/<token>
    if request.method == 'POST':
        data = request.get_json()
        user_id = data.get('user_id') # This is insecure, only for demo
        new_password = data.get('new_password')
        confirm_password = data.get('confirm_password') # Added confirmation check

        if not user_id or not new_password or not confirm_password:
             return jsonify({'success': False, 'message': 'All fields are required'}), 400

        if new_password != confirm_password:
             return jsonify({'success': False, 'message': 'Passwords do not match'}), 400

        if len(new_password) < 6:
            return jsonify({'success': False, 'message': 'Password must be at least 6 characters long'}), 400

        user = User.query.get(user_id)
        if not user:
            return jsonify({'success': False, 'message': 'Invalid user or expired link'}), 404

        user.password = generate_password_hash(new_password)
        db.session.commit()

        flash('Password has been changed successfully. Please log in.', 'success')
        return jsonify({'success': True, 'message': 'Password has been changed successfully'})

    # This GET part relies on the insecure user_id from forgot_password simulation
    user_id = request.args.get('user_id')
    if not user_id:
        flash('Invalid or missing reset identifier.', 'danger')
        return redirect(url_for('login'))
    return render_template('reset-password.html', user_id=user_id)


# --- [MODULE 1] Profile Management ---
@app.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    profile = Profile.query.filter_by(user_id=session['user_id']).first()
    if not profile:
        # Create one if it doesn't exist (shouldn't happen with register logic)
        profile = Profile(user_id=session['user_id'])
        db.session.add(profile)
        db.session.commit()

    if request.method == 'POST':
        profile.subjects_of_interest = request.form.get('subjects_of_interest', '').strip()
        profile.preferred_difficulty = request.form.get('preferred_difficulty', 'medium')
        db.session.commit()
        flash('Profile updated successfully!', 'success')
        return redirect(url_for('profile'))

    # [MODULE 1] Get performance history
    attempts = QuizAttempt.query.filter_by(user_id=session['user_id']).order_by(QuizAttempt.completed_at.desc()).limit(10).all()
    history = []
    for a in attempts:
        # Calculate max weighted score for percentage calculation
        max_weighted = calculate_max_weighted_score_from_attempt(a)
        # Use max_weighted for percentage if available, otherwise fallback to total_questions
        percentage = round((a.score / max_weighted * 100), 1) if max_weighted > 0 else (
            round((a.score / a.total_questions * 100), 1) if a.total_questions > 0 else 0
        )
        history.append({
            'id': a.id,
            'topic': a.topic,
            'score': a.score,
            'total': a.total_questions,
            'percentage': percentage,
            'date': a.completed_at.strftime('%Y-%m-%d %H:%M') # More precise date
        })

    return render_template('profile.html', profile=profile, history=history, username=session.get('username'))


# --- [MODULE 2] Content Ingestion ---

def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in app.config['ALLOWED_EXTENSIONS']

# --- [MODULE 2] NLP Helper Functions ---

def smart_text_chunking(text: str, max_chunk_size: int = 2000, overlap: int = 200) -> List[str]:
    """
    Intelligently chunk text into semantically meaningful pieces.
    Tries to split at sentence boundaries to preserve context.
    """
    if not text or len(text.strip()) == 0:
        return []
    
    # If text is short enough, return as single chunk
    if len(text) <= max_chunk_size:
        return [text.strip()]
    
    chunks = []
    
    # Use spaCy if available for better sentence segmentation
    if NLP_AVAILABLE and nlp_model:
        try:
            doc = nlp_model(text)
            sentences = [sent.text.strip() for sent in doc.sents]
        except Exception as e:
            debug_log(f"[NLP] Error in spaCy processing, using fallback: {e}", "ERROR")
            sentences = None
    else:
        sentences = None
    
    # Fallback to NLTK sentence tokenization
    if sentences is None and NLTK_AVAILABLE and sent_tokenize:
        try:
            sentences = sent_tokenize(text)
        except Exception as e:
            debug_log(f"[NLP] Error in NLTK tokenization: {e}", "ERROR")
            sentences = None
    
    # Final fallback: split by periods and newlines
    if sentences is None:
        sentences = re.split(r'[.!?]\s+|\n+', text)
        sentences = [s.strip() for s in sentences if s.strip()]
    
    # Build chunks from sentences
    current_chunk = ""
    for sentence in sentences:
        # If adding this sentence would exceed max size, save current chunk and start new one
        if current_chunk and len(current_chunk) + len(sentence) + 1 > max_chunk_size:
            chunks.append(current_chunk.strip())
            # Start new chunk with overlap from previous chunk
            if overlap > 0 and current_chunk:
                # Get last few sentences for overlap
                last_sentences = current_chunk.split('.')[-overlap//50:]  # Approximate overlap
                current_chunk = '. '.join(last_sentences) + '. ' + sentence
            else:
                current_chunk = sentence
        else:
            if current_chunk:
                current_chunk += ". " + sentence
            else:
                current_chunk = sentence
    
    # Add the last chunk
    if current_chunk.strip():
        chunks.append(current_chunk.strip())
    
    return chunks if chunks else [text.strip()]

def extract_key_entities(text: str, max_entities: int = 10) -> List[str]:
    """
    Extract key entities (topics, concepts) from text using NLP.
    Returns a list of important entities/terms.
    """
    if not text or len(text.strip()) < 50:
        return []
    
    entities = []
    
    # Use spaCy for named entity recognition and noun phrases
    if NLP_AVAILABLE and nlp_model:
        try:
            doc = nlp_model(text[:5000])  # Process first 5000 chars for efficiency
            # Extract named entities
            for ent in doc.ents:
                if ent.label_ in ['ORG', 'PERSON', 'GPE', 'EVENT', 'PRODUCT']:
                    entities.append(ent.text)
            
            # Extract noun phrases (key concepts)
            for chunk in doc.noun_chunks:
                if len(chunk.text.split()) <= 4:  # Keep phrases up to 4 words
                    entities.append(chunk.text.lower())
            
            # Get most important keywords (nouns and adjectives)
            keywords = []
            for token in doc:
                if (token.pos_ in ['NOUN', 'PROPN', 'ADJ'] and 
                    not token.is_stop and 
                    not token.is_punct and
                    len(token.text) > 2):
                    keywords.append(token.lemma_.lower())
            
            entities.extend(keywords[:max_entities])
        except Exception as e:
            debug_log(f"[NLP] Error extracting entities with spaCy: {e}", "ERROR")
    
    # Fallback to NLTK-based keyword extraction
    if not entities and NLTK_AVAILABLE and word_tokenize and stopwords:
        try:
            words = word_tokenize(text.lower())
            stop_words = set(stopwords.words('english'))
            # Filter out stopwords and short words
            keywords = [w for w in words if w not in stop_words and len(w) > 3]
            # Get most common keywords
            from collections import Counter
            word_freq = Counter(keywords)
            entities = [word for word, count in word_freq.most_common(max_entities)]
        except Exception as e:
            debug_log(f"[NLP] Error extracting entities with NLTK: {e}", "ERROR")
    
    # Remove duplicates and return
    unique_entities = list(dict.fromkeys(entities))[:max_entities]
    return unique_entities

def summarize_text(text: str, max_sentences: int = 5) -> str:
    """
    Create a brief summary of the text by extracting key sentences.
    Uses sentence importance scoring.
    """
    if not text or len(text.strip()) < 200:
        return text.strip()
    
    # Use spaCy for better sentence extraction
    if NLP_AVAILABLE and nlp_model:
        try:
            doc = nlp_model(text[:3000])  # Process first 3000 chars
            sentences = [sent.text.strip() for sent in doc.sents]
            
            # Score sentences by keyword frequency
            if len(sentences) <= max_sentences:
                return ' '.join(sentences)
            
            # Simple scoring: sentences with more important words
            scores = []
            for sent in sentences:
                sent_doc = nlp_model(sent)
                # Count important words (nouns, proper nouns)
                important_words = sum(1 for token in sent_doc if token.pos_ in ['NOUN', 'PROPN'])
                scores.append((sent, important_words))
            
            # Sort by score and take top sentences
            scores.sort(key=lambda x: x[1], reverse=True)
            summary_sentences = [s[0] for s in scores[:max_sentences]]
            summary_sentences.sort(key=lambda s: sentences.index(s))  # Maintain original order
            
            return ' '.join(summary_sentences)
        except Exception as e:
            debug_log(f"[NLP] Error summarizing with spaCy: {e}", "ERROR")
    
    # Fallback: take first N sentences
    if NLTK_AVAILABLE and sent_tokenize:
        try:
            sentences = sent_tokenize(text)
            if len(sentences) <= max_sentences:
                return ' '.join(sentences)
            return ' '.join(sentences[:max_sentences])
        except Exception:
            pass
    
    # Final fallback: simple truncation
    sentences = re.split(r'[.!?]\s+', text)
    if len(sentences) <= max_sentences:
        return text
    return '. '.join(sentences[:max_sentences]) + '...'

def enhance_text_cleaning(text: str) -> str:
    """
    Enhanced text cleaning using NLP techniques.
    Removes extra whitespace, normalizes text, and improves readability.
    """
    if not text:
        return ""
    
    # Basic cleaning
    cleaned = re.sub(r'\s+', ' ', text).strip()
    
    # Use NLP for better cleaning if available
    if NLP_AVAILABLE and nlp_model:
        try:
            # Process text to normalize whitespace around punctuation
            doc = nlp_model(cleaned[:10000])  # Process in chunks for long texts
            normalized_sentences = []
            for sent in doc.sents:
                sent_text = sent.text.strip()
                # Fix spacing around punctuation
                sent_text = re.sub(r'\s+([.,!?;:])', r'\1', sent_text)
                sent_text = re.sub(r'([.,!?;:])\s*([.,!?;:])', r'\1 \2', sent_text)
                normalized_sentences.append(sent_text)
            cleaned = ' '.join(normalized_sentences)
        except Exception as e:
            debug_log(f"[NLP] Error in enhanced cleaning: {e}", "ERROR")
    
    # Remove excessive newlines and normalize
    cleaned = re.sub(r'\n{3,}', '\n\n', cleaned)
    cleaned = re.sub(r' {2,}', ' ', cleaned)
    
    return cleaned.strip()

def process_pdf(filepath: str) -> str:
    """Extracts text from a PDF file with NLP-enhanced processing."""
    if not fitz:
        return "Error: PyMuPDF (fitz) is not installed. Cannot process PDF."

    text = ""
    try:
        with fitz.open(filepath) as doc:
            for page in doc:
                text += page.get_text() + "\n" # Add newline between pages
    except Exception as e:
        print(f"Error processing PDF {filepath}: {str(e)}")
        return f"Error processing PDF: {str(e)}"

    # Use enhanced NLP cleaning
    cleaned_text = enhance_text_cleaning(text)
    
    # Log extracted entities for debugging (optional)
    if NLP_AVAILABLE or NLTK_AVAILABLE:
        entities = extract_key_entities(cleaned_text[:10000], max_entities=5)  # Sample first 10k chars
        if entities:
            debug_log(f"[NLP] Key entities extracted from PDF: {', '.join(entities[:5])}")
    
    return cleaned_text

def process_url(url: str) -> str:
    """Fetch and parse text content from a URL."""
    if not requests or not BeautifulSoup:
        return "Error: Web scraping libraries (requests, beautifulsoup4) are not installed. Please install them with: pip install requests beautifulsoup4"
    
    try:
        # Validate URL format
        parsed_url = urlparse(url)
        if not parsed_url.scheme or not parsed_url.netloc:
            return "Error: Invalid URL format. Please provide a complete URL (e.g., https://example.com)"
        
        # Add protocol if missing
        if not parsed_url.scheme:
            url = 'https://' + url
            parsed_url = urlparse(url)
        
        print(f"[INFO] Processing URL: {url}")
        
        # Set headers to mimic a real browser
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.5',
            'Accept-Encoding': 'gzip, deflate',
            'Connection': 'keep-alive',
        }
        
        # Make request with timeout
        response = requests.get(url, headers=headers, timeout=10, allow_redirects=True)
        response.raise_for_status()  # Raise exception for bad status codes
        
        # Check content type
        content_type = response.headers.get('content-type', '').lower()
        if 'text/html' not in content_type:
            return f"Error: URL does not contain HTML content. Content type: {content_type}"
        
        # Parse HTML
        soup = BeautifulSoup(response.content, 'html.parser')
        
        # Remove script and style elements
        for script in soup(["script", "style", "nav", "header", "footer", "aside"]):
            script.decompose()
        
        # Extract text from main content areas
        text_content = ""
        
        # Try to find main content areas
        main_content = soup.find('main') or soup.find('article') or soup.find('div', class_=re.compile(r'content|main|article|post'))
        
        if main_content:
            text_content = main_content.get_text()
        else:
            # Fallback to body content
            body = soup.find('body')
            if body:
                text_content = body.get_text()
            else:
                text_content = soup.get_text()
        
        # Use enhanced NLP cleaning
        cleaned_text = enhance_text_cleaning(text_content)
        
        # Check if we got meaningful content
        if len(cleaned_text) < 100:
            return f"Error: Could not extract sufficient content from URL. Only found {len(cleaned_text)} characters. The page might be empty or require JavaScript to load content."
        
        # Limit content length to prevent memory issues
        if len(cleaned_text) > 50000:
            cleaned_text = cleaned_text[:50000] + "... [Content truncated]"
        
        # Log extracted entities for debugging (optional)
        if NLP_AVAILABLE or NLTK_AVAILABLE:
            entities = extract_key_entities(cleaned_text[:10000], max_entities=5)
            if entities:
                debug_log(f"[NLP] Key entities extracted from URL: {', '.join(entities[:5])}")
        
        print(f"[INFO] Successfully extracted {len(cleaned_text)} characters from {url}")
        return cleaned_text
        
    except requests.exceptions.Timeout:
        return "Error: Request timed out. The website took too long to respond."
    except requests.exceptions.ConnectionError:
        return "Error: Could not connect to the URL. Please check if the URL is correct and accessible."
    except requests.exceptions.HTTPError as e:
        return f"Error: HTTP error {e.response.status_code}. The website returned an error."
    except requests.exceptions.RequestException as e:
        return f"Error: Request failed - {str(e)}"
    except Exception as e:
        print(f"[ERROR] Unexpected error processing URL {url}: {e}")
        return f"Error: Unexpected error occurred while processing the URL - {str(e)}"
def process_text(text: str) -> str:
    """Enhanced text processing with NLP for pasted text."""
    # Use enhanced NLP cleaning
    cleaned_text = enhance_text_cleaning(text)
    
    # Log extracted entities for debugging (optional)
    if NLP_AVAILABLE or NLTK_AVAILABLE:
        entities = extract_key_entities(cleaned_text[:10000], max_entities=5)
        if entities:
            debug_log(f"[NLP] Key entities extracted from text: {', '.join(entities[:5])}")
    
    return cleaned_text


@app.route('/upload-material', methods=['GET', 'POST'])
@login_required
def upload_material():
    if request.method == 'POST':
        # Verify CSRF token
        form_token = request.form.get('csrf_token')
        session_token = session.get('csrf_token')
        if not form_token or not session_token or form_token != session_token:
            flash('Security token mismatch. Please try again.', 'danger')
            return redirect(url_for('upload_material'))
        
        title = request.form.get('title', '').strip()
        # Use the hidden input value which JS updates
        upload_type = request.form.get('upload_type') 

        if not title:
            flash('Please provide a title for your material.', 'danger')
            return redirect(request.url)

        content = ""
        material_type = "text" # Default

        if upload_type == 'text':
            pasted_content = request.form.get('pasted_text', '')
            if not pasted_content.strip():
                 flash('Pasted text cannot be empty.', 'danger')
                 return redirect(request.url)
            content = process_text(pasted_content)
            material_type = "text"

        elif upload_type == 'url':
            material_url = request.form.get('material_url', '')
            if not material_url.strip():
                 flash('URL cannot be empty.', 'danger')
                 return redirect(request.url)
            
            content = process_url(material_url)
            material_type = "url"
            
            # Check if URL processing failed
            if content.startswith("Error:"):
                flash(f'URL processing failed: {content}', 'danger')
                return redirect(request.url)


        elif upload_type == 'file':
            if 'material_file' not in request.files:
                flash('No file part selected.', 'danger')
                return redirect(request.url)
            file = request.files['material_file']
            if file.filename == '':
                flash('No file selected for upload.', 'danger')
                return redirect(request.url)

            if file and allowed_file(file.filename):
                filename = secure_filename(file.filename)
                user_id = get_current_user_id() or session.get('user_id')
                if not user_id:
                    flash('Authentication error. Please log in again.', 'danger')
                    return redirect(url_for('login'))
                filepath = os.path.join(app.config['UPLOAD_FOLDER'], f"{user_id}_{datetime.now().strftime('%Y%m%d%H%M%S')}_{filename}")
                try:
                    file.save(filepath)

                    if filename.lower().endswith('.pdf'):
                        content = process_pdf(filepath)
                        material_type = "pdf"
                    elif filename.lower().endswith('.txt'):
                        try:
                            with open(filepath, 'r', encoding='utf-8') as f:
                                content = process_text(f.read())
                            material_type = "text"
                        except Exception as read_err:
                            flash(f'Error reading text file: {read_err}', 'danger')
                            os.remove(filepath) # Clean up failed upload
                            return redirect(request.url)

                    # Optional: Remove the file after processing if no longer needed
                    # os.remove(filepath)

                    # Check if PDF processing itself returned an error message
                    if content.startswith("Error:"):
                        flash(content, 'danger')
                        if os.path.exists(filepath): os.remove(filepath)
                        return redirect(request.url)

                except Exception as save_err:
                     flash(f'Error saving or processing file: {save_err}', 'danger')
                     if os.path.exists(filepath): os.remove(filepath) # Clean up partial upload
                     return redirect(request.url)

            else:
                flash('Invalid file type. Only PDF and TXT files are allowed.', 'danger')
                return redirect(request.url)
        else:
             flash('Invalid upload type selected.', 'danger')
             return redirect(request.url)


        # Final check if content extraction succeeded before saving
        if not content or not content.strip() or content.startswith("Error:"):
            flash('Could not extract meaningful content from the source. Please check the source or try a different method.', 'danger')
            # Clean up uploaded file if it exists and failed
            if upload_type == 'file' and 'filepath' in locals() and os.path.exists(filepath):
                 os.remove(filepath)
            return redirect(request.url)

        # Save to database
        user_id = get_current_user_id() or session.get('user_id')
        if not user_id:
            flash('Authentication error. Please log in again.', 'danger')
            return redirect(url_for('login'))
            
        new_material = LearningMaterial(
            user_id=user_id,
            title=title,
            content=content,
            material_type=material_type
        )
        db.session.add(new_material)
        db.session.commit()

        flash(f'Material "{title}" ({material_type.upper()}) processed and saved successfully!', 'success')
        return redirect(url_for('list_materials'))
    
    # Generate CSRF token for GET request
    if 'csrf_token' not in session:
        session['csrf_token'] = secrets.token_hex(16)
    
    return render_template('upload_material.html', csrf_token=session['csrf_token'])

@app.route('/materials')
@login_required
def list_materials():
    """Lists all uploaded materials for the user."""
    materials = LearningMaterial.query.filter_by(user_id=session['user_id']).order_by(LearningMaterial.created_at.desc()).all()
    return render_template('list_materials.html', materials=materials)

@app.route('/material/<int:material_id>')
@login_required
def view_material(material_id):
    """View the content of a material and offer to generate a quiz from it."""
    material = LearningMaterial.query.filter_by(id=material_id, user_id=session['user_id']).first_or_404()
    return render_template('view_material.html', material=material)

@app.route('/api/material/<int:material_id>/summary')
@login_required
def get_material_summary(material_id):
    """Get NLP-enhanced summary and key entities of a material."""
    try:
        material = LearningMaterial.query.filter_by(id=material_id, user_id=session['user_id']).first_or_404()
        
        summary = None
        key_entities = []
        
        # Generate summary if NLP is available
        if NLP_AVAILABLE or NLTK_AVAILABLE:
            summary = summarize_text(material.content, max_sentences=5)
            key_entities = extract_key_entities(material.content, max_entities=10)
        else:
            # Fallback: simple truncation
            content = material.content
            if len(content) > 500:
                summary = content[:500] + "..."
            else:
                summary = content
        
        return jsonify({
            'success': True,
            'summary': summary,
            'key_entities': key_entities,
            'material_id': material_id,
            'title': material.title,
            'content_length': len(material.content)
        })
    except Exception as e:
        debug_log(f"Error generating material summary: {e}", "ERROR")
        return jsonify({
            'success': False,
            'message': 'Could not generate material summary.'
        }), 500


# --- Quiz Routes ---

@app.route('/quiz')
@login_required
def quiz():
    # Check if generating from a specific material
    material_id = request.args.get('material_id')
    material_topic = "General Knowledge" # Default topic
    material_id_to_pass = None # Ensure None if not valid

    if material_id:
        try:
             material_id_int = int(material_id)
             material = LearningMaterial.query.filter_by(id=material_id_int, user_id=session['user_id']).first()
             if material:
                 material_topic = material.title
                 material_id_to_pass = material_id_int # Valid ID found
             else:
                  flash("Material not found or doesn't belong to you.", "warning")
        except ValueError:
             flash("Invalid material ID provided.", "warning")

    # Pass material_id_to_pass (which is None if invalid/not found)
    return render_template('quiz.html', material_id=material_id_to_pass, material_topic=material_topic)


@app.route('/api/test-groq')
def test_groq():
    """Test endpoint to verify Groq API is configured correctly"""
    try:
        # Use the centralized function which includes checks
        groq_client = get_groq_client()

        # Test with a simple request
        response = groq_client.chat.completions.create(
            model="llama-3.1-8b-instant",
            messages=[
                {"role": "system", "content": "You respond concisely."},
                {"role": "user", "content": "Reply with the single word: OK"}
            ],
            max_tokens=8,
            temperature=0.0
        )

        # Check if response has choices
        if not response.choices or len(response.choices) == 0:
            return jsonify({
                'success': False,
                'message': 'Groq API returned empty response.'
            }), 500

        return jsonify({
            'success': True,
            'message': 'Groq API is configured correctly and reachable!',
            'test_response': response.choices[0].message.content.strip() if response.choices[0].message.content else 'OK'
        })

    except ValueError as ve: # Catch specific error from get_groq_client
       return jsonify({
            'success': False,
            'message': f'Groq API configuration error: {str(ve)}',
            'help': 'Please create a .env file in the root directory with GROQ_API_KEY=your_actual_key'
       }), 500
    except Exception as e:
       return jsonify({
            'success': False,
            'message': f'Groq API test failed: {str(e)}',
            'error_type': type(e).__name__
       }), 500

@app.route('/api/generate-quiz', methods=['POST'])
@login_required
def generate_quiz():
    data = request.get_json()
    if not data:
         return jsonify({'success': False, 'message': 'Invalid request payload.'}), 400

    topic = data.get('topic', 'General Knowledge').strip()
    try:
         num_questions = int(data.get('num_questions', 10))
    except (ValueError, TypeError):
         return jsonify({'success': False, 'message': 'Number of questions must be an integer.'}), 400

    difficulty = str(data.get('difficulty', 'mixed')).lower().strip()

    # Validate num_questions range
    num_questions = min(max(num_questions, 5), 30) # Reduced max slightly for stability

    # Validate difficulty (supports Bloom's taxonomy and basic levels)
    bloom_levels = ['remember', 'understand', 'apply', 'analyze', 'evaluate', 'create']
    basic_levels = ['easy', 'medium', 'hard', 'mixed']
    if difficulty not in bloom_levels + basic_levels:
        difficulty = 'mixed'

    # [MODULE 2] Check for context from uploaded material
    material_id = data.get('material_id') # Can be None or empty string
    context_text = None
    if material_id:
        try:
            material_id_int = int(material_id)
            material = LearningMaterial.query.filter_by(id=material_id_int, user_id=session['user_id']).first()
            if material:
                raw_content = material.content
                # Use NLP to optimize context for quiz generation
                # If content is very long, use smart chunking or summarization
                if len(raw_content) > 10000:  # Very long content
                    # Use summarization for very long materials
                    if NLP_AVAILABLE or NLTK_AVAILABLE:
                        context_text = summarize_text(raw_content, max_sentences=20)
                        print(f"[v1][NLP] Material is very long ({len(raw_content)} chars), using summarized version ({len(context_text)} chars)")
                    else:
                        # Fallback: truncate to first 10000 chars
                        context_text = raw_content[:10000] + "..."
                elif len(raw_content) > 5000:  # Long content
                    # Use smart chunking to get most relevant parts
                    if NLP_AVAILABLE or NLTK_AVAILABLE:
                        chunks = smart_text_chunking(raw_content, max_chunk_size=3000, overlap=200)
                        # Use first chunk (most likely contains introduction/key concepts)
                        if chunks and len(chunks) > 0:
                            context_text = chunks[0]
                            print(f"[v1][NLP] Material is long ({len(raw_content)} chars), using smart chunked version")
                        else:
                            context_text = raw_content[:5000]
                            print(f"[v1][NLP] Chunking failed, using truncated version")
                    else:
                        context_text = raw_content[:5000]
                else:
                    context_text = raw_content
                
                # Override topic only if using material
                topic = material.title
                print(f"[v1][INFO] Generating quiz from material: {material.title} (ID: {material_id_int}), context length: {len(context_text)}")
            else:
                 print(f"[v1][WARN] Material ID {material_id_int} provided but not found for user {session['user_id']}.")
                 # Proceed without context, using the topic from the request
        except (ValueError, TypeError):
             print(f"[v1][WARN] Invalid material_id received: {material_id}. Proceeding without context.")


    try:
        # Centralized client getting with checks
        groq_client = get_groq_client()

        print(f"[v1][INFO] Generating quiz request: topic='{topic}', questions={num_questions}, difficulty='{difficulty}', context_present={bool(context_text)}")

        # Simplified to one batch for potentially better reliability with smaller counts
        batch_count = num_questions
        distribution = choose_type_distribution(batch_count)

        # [MODULE 3] Use the modified build_prompt
        prompt = build_prompt(topic, batch_count, difficulty, distribution, context_text)

        print(f"[v1][INFO] Sending request for {batch_count} questions...")
        response = groq_client.chat.completions.create(
            model="llama-3.1-8b-instant", # Or try "mixtral-8x7b-32768" if JSON is inconsistent
            messages=[{"role": "user", "content": prompt}],
            temperature=0.5, # Slightly lower temp might help JSON structure
            max_tokens=4096, # Increased max_tokens
        )
        
        # Check if response has choices
        if not response.choices or len(response.choices) == 0:
            print(f"[v1][ERROR] Groq API returned empty response")
            return jsonify({
                'success': False,
                'message': 'AI service returned empty response. Please try again.'
            }), 500
            
        content = response.choices[0].message.content or ""
        print(f"[v1][DEBUG] Raw Groq response preview: {content[:300]}...")

        items = extract_json_array(content)

        if items is None:
            print(f"[v1][ERROR] JSON extraction failed. Raw content: {content}")
            # Try to find common non-JSON text issues
            if "```json" in content or "```" in content:
                 error_detail = "AI response contained markdown formatting around the JSON."
            elif not content.strip().startswith("["):
                 error_detail = "AI response did not start with a JSON array."
            else:
                 error_detail = "Could not parse JSON structure from AI response."
            return jsonify({
                'success': False,
                'message': f'Failed to parse quiz data from AI. {error_detail} Please try reducing questions or simplifying the topic.'
            }), 500

        cleaned = sanitize_items(items)
        print(f"[v1][INFO] Parsed and sanitized {len(cleaned)} valid questions.")

        all_items = dedupe_by_question(cleaned)
        print(f"[v1][INFO] Deduplicated to {len(all_items)} unique questions.")

        if len(all_items) < min(5, num_questions): # Ensure at least 5 or requested number if less
            print(f"[v1][ERROR] Generated too few valid questions: {len(all_items)} (requested {num_questions})")
            return jsonify({
                'success': False,
                'message': f'AI generated too few valid questions ({len(all_items)}). Please try again, perhaps with a different topic or fewer questions.'
            }), 500

        # Trim if we got more than requested
        if len(all_items) > num_questions:
            all_items = all_items[:num_questions]

        print(f"[v1][SUCCESS] Final generated quiz: {len(all_items)} questions for topic '{topic}'")
        return jsonify({
            'success': True,
            'quiz': all_items,
            'topic': topic # Return the final topic used (could be from material)
        })

    except ValueError as ve: # Catch API key config errors from get_groq_client
       print(f"[v1][ERROR] Configuration error: {str(ve)}")
       return jsonify({'success': False, 'message': str(ve)}), 500
    except Exception as e:
        error_type = type(e).__name__
        error_msg = str(e)
        print(f"[v1][ERROR] Unexpected error in /api/generate-quiz: {error_type}: {error_msg}")
        # Log the full traceback to the console for detailed debugging
        import traceback
        traceback.print_exc()

        user_message = f'An unexpected server error occurred ({error_type}). Please try again later.'
        if 'rate' in error_msg.lower() or 'limit' in error_msg.lower():
             user_message = 'Rate limit exceeded. Please wait a moment and try again.'
        elif 'network' in error_msg.lower() or 'connection' in error_msg.lower():
             user_message = 'Network error contacting AI service. Please check your connection and try again.'

        return jsonify({
            'success': False,
            'message': user_message,
            'error_type': error_type
        }), 500


# --- [MODULE 4] Adaptive Learning: Generate Single Question On-Demand ---
@app.route('/api/generate-question', methods=['POST'])
@login_required
def generate_single_question():
    """
    Generate a single question on-demand with the current difficulty level.
    This enables true adaptive learning where difficulty changes affect the next question.
    """
    data = request.get_json()
    topic = data.get('topic', 'General Knowledge').strip()
    difficulty = data.get('difficulty', 'medium').strip().lower()
    material_id = data.get('material_id')
    asked_questions = data.get('asked_questions', [])  # List of question texts already asked

    # Validate difficulty (supports Bloom's taxonomy and basic levels)
    bloom_levels = ['remember', 'understand', 'apply', 'analyze', 'evaluate', 'create']
    basic_levels = ['easy', 'medium', 'hard', 'mixed']
    if difficulty not in bloom_levels + basic_levels:
        difficulty = 'medium'

    # Get context from material if provided
    context_text = None
    if material_id:
        try:
            material_id = int(material_id)
            material = LearningMaterial.query.get(material_id)
            if material and material.user_id == session['user_id']:
                context_text = material.content or None
                if context_text:
                    topic = material.title or topic  # Use material title as topic if available
        except (ValueError, TypeError):
            print(f"[v1][WARN] Invalid material_id in single question gen: {material_id}")

    def respond_with_fallback(reason: str, source_error: Optional[Exception] = None):
        """Return a locally sourced question when AI generation fails."""
        fallback_question = build_fallback_question(topic, difficulty, asked_questions)
        log_prefix = f"[v1][FALLBACK] {reason}"
        if source_error is not None:
            print(f"{log_prefix} | {type(source_error).__name__}: {source_error}")
        else:
            print(log_prefix)

        try:
            if 'quiz_types_seen' not in session:
                session['quiz_types_seen'] = []
            fallback_type = fallback_question.get('question_type', 'mcq_single')
            session['quiz_types_seen'].append(fallback_type)
            session.modified = True
        except Exception as session_err:
            print(f"[v1][FALLBACK] Warning: could not update session types: {session_err}")

        return jsonify({
            'success': True,
            'question': fallback_question,
            'fallback': True,
            'message': reason
        })

    # FIX: Add retry logic with exponential backoff for rate limiting
    max_retries = 3
    base_delay = 1  # seconds
    
    for attempt in range(max_retries):
        try:
            groq_client = get_groq_client()
            
            # IMPROVED: Generate 10 questions with diverse types to ensure maximum variety
            # This greatly increases the chance of getting all 5 different types
            # IMPROVED: Generate 15 questions with all 5 diverse types to ensure maximum variety
            # This ensures we get short_answer questions in the distribution
            distribution = choose_type_distribution(15)
            prompt = build_prompt(topic, 15, difficulty, distribution, context_text)
            
            print(f"[v1][INFO] Generating 15 diverse questions for selection: topic='{topic}', difficulty='{difficulty}', distribution={distribution} (attempt {attempt + 1}/{max_retries})")
            
            response = groq_client.chat.completions.create(
                model="llama-3.1-8b-instant",
                messages=[{"role": "user", "content": prompt}],
                temperature=0.7,  # Slightly higher temp for more variety
                max_tokens=2048,
            )
            
            # Check if response has choices
            if not response.choices or len(response.choices) == 0:
                print(f"[v1][ERROR] Groq API returned empty response for single question")
                if attempt < max_retries - 1:
                    continue
                return respond_with_fallback('AI service returned an empty response; providing fallback question.')
                
            content = response.choices[0].message.content or ""
            
            items = extract_json_array(content)
            if items is None or len(items) == 0:
                print(f"[v1][ERROR] Failed to generate question. Raw response: {content[:200]}")
                if attempt < max_retries - 1:
                    continue
                return respond_with_fallback('AI response could not be parsed; providing fallback question.')
            
            cleaned = sanitize_items(items)
            if len(cleaned) == 0:
                if attempt < max_retries - 1:
                    continue
                return respond_with_fallback('AI response did not contain valid questions; providing fallback question.')
            
            # Filter out questions that have already been asked
            asked_questions_lower = [q.lower().strip() for q in asked_questions]
            new_questions = [
                q for q in cleaned 
                if q.get('question', '').lower().strip() not in asked_questions_lower
            ]
            
            # IMPROVED: Try to pick a question of a type that hasn't been asked yet
            # This ensures more diversity across different question types
            if new_questions:
                # Group new questions by type
                questions_by_type = {}
                for q in new_questions:
                    qtype = q.get('question_type', 'mcq_single')
                    if qtype not in questions_by_type:
                        questions_by_type[qtype] = []
                    questions_by_type[qtype].append(q)
                
                # IMPROVED: Get types that have been asked from session cache
                if 'quiz_types_seen' not in session:
                    session['quiz_types_seen'] = []
                asked_types = set(session.get('quiz_types_seen', []))
                
                # Try to pick from types that haven't been asked recently
                for qtype, questions in questions_by_type.items():
                    if qtype not in asked_types:
                        print(f"[v1][INFO] Selecting {qtype} question for diversity")
                        selected_question = questions[0]
                        # Track this type in session
                        session['quiz_types_seen'].append(qtype)
                        session.modified = True
                        break
                else:
                    # All types have been asked, pick first and add to session
                    selected_question = new_questions[0]
                    qtype = selected_question.get('question_type', 'mcq_single')
                    if qtype not in session.get('quiz_types_seen', []):
                        session['quiz_types_seen'].append(qtype)
                        session.modified = True
            elif cleaned:
                # Fallback: use any cleaned question if no new unique questions
                selected_question = cleaned[0]
                if 'quiz_types_seen' not in session:
                    session['quiz_types_seen'] = []
                qtype = selected_question.get('question_type', 'mcq_single')
                if qtype not in session['quiz_types_seen']:
                    session['quiz_types_seen'].append(qtype)
                    session.modified = True
            else:
                print(f"[v1][ERROR] No valid questions generated")
                if attempt < max_retries - 1:
                    continue
                return respond_with_fallback('AI could not generate a valid question; providing fallback question.')
            
            print(f"[v1][SUCCESS] Generated single question for topic '{topic}' at difficulty '{difficulty}'")
            selected_question.setdefault('difficulty', selected_question.get('difficulty_level', difficulty))
            selected_question['source'] = 'groq_ai'
            return jsonify({
                'success': True,
                'question': selected_question
            })
            
        except Exception as e:
            error_type = type(e).__name__
            error_msg = str(e)
            
            # Check if it's a rate limit error
            if 'rate' in error_msg.lower() or 'RateLimitError' in error_type:
                if attempt < max_retries - 1:
                    # Exponential backoff
                    import time
                    delay = base_delay * (2 ** attempt)
                    print(f"[v1][WARN] Rate limit hit. Retrying in {delay} seconds... (attempt {attempt + 1}/{max_retries})")
                    time.sleep(delay)
                    continue  # Retry
                else:
                    # Max retries reached
                    print(f"[v1][ERROR] Rate limit error after {max_retries} attempts")
                    return respond_with_fallback('AI service is currently busy; providing fallback question.', e)
            
            # Other errors - don't retry
            print(f"[v1][ERROR] Error generating single question: {error_type}: {error_msg}")
            import traceback
            traceback.print_exc()
            
            if attempt < max_retries - 1 and 'timeout' in error_msg.lower():
                # Retry on timeout
                import time
                time.sleep(1)
                continue
            
            return respond_with_fallback(f'AI error encountered ({error_type}); providing fallback question.', e)
    
    # Should not reach here, but just in case
    return respond_with_fallback('Unable to generate question after multiple attempts; providing fallback question.')


@app.route('/api/save-attempt', methods=['POST'])
@login_required
def save_attempt():
    data = request.get_json() or {}
    topic = data.get('topic')
    score = data.get('score')
    total_questions = data.get('total_questions')
    answers = data.get('answers', []) # Expecting list of answer details from quiz.js

    print(f"[DEBUG] save_attempt received: topic='{topic}', score={score}, total_questions={total_questions}, answers_count={len(answers)}")

    if not topic or score is None or total_questions is None or not isinstance(answers, list):
        print(f"[v1][ERROR] Invalid payload received in save_attempt: {data}")
        return jsonify({'success': False, 'message': 'Invalid payload structure.'}), 400

    try:
        score_int = int(score)
        total_questions_int = int(total_questions)
    except (ValueError, TypeError):
        return jsonify({'success': False, 'message': 'Score and total questions must be integers.'}), 400


    try:
        # Calculate difficulty-based score
        weighted_score = 0
        max_weighted_score = 0  # Maximum possible weighted score
        correct_count = 0
        
        # Get user ID safely
        user_id = get_current_user_id() or session.get('user_id')
        if not user_id:
            return jsonify({'success': False, 'message': 'Authentication error. Please log in again.'}), 401
        
        attempt = QuizAttempt(
            user_id=user_id,
            topic=str(topic)[:100], # Limit topic length
            score=score_int,  # Temporarily use simple score, will update after calculating weighted score
            total_questions=total_questions_int
        )
        db.session.add(attempt)
        db.session.flush()  # Get attempt.id before adding answers

        saved_answers_count = 0
        for a in answers:
            # Add more validation for each answer's structure
            if not isinstance(a, dict) or 'question' not in a or 'evaluation' not in a:
                print(f"[v1][WARN] Skipping malformed answer entry in save_attempt: {a}")
                continue

            try:
                question = a.get('question', {})
                evaluation = a.get('evaluation', {})
                feedback = a.get('feedback', {}) # Feedback object from frontend
                
                # Basic validation of inner structures
                if not isinstance(question, dict) or not isinstance(evaluation, dict):
                    print(f"[v1][WARN] Skipping answer with malformed inner structure: {a}")
                    continue

                is_correct = bool(evaluation.get('is_correct', False))
                difficulty = question.get('difficulty', 'medium')  # Get difficulty from question
                
                # Calculate points for this question (max possible)
                question_points = calculate_difficulty_score(difficulty)
                max_weighted_score += question_points  # Add to max possible score
                
                # Calculate weighted score based on difficulty (only for correct answers)
                if is_correct:
                    weighted_score += question_points
                    correct_count += 1

                qa = QuizAnswer(
                    attempt_id=attempt.id,
                    question_text=str(question.get('question', 'Missing Question Text'))[:10000],
                    question_type=str(question.get('question_type', 'unknown'))[:32],
                    # Safely handle options and answers serialization
                    options_json=json.dumps(question.get('options')) if question.get('options') is not None else None,
                    correct_answer_json=json.dumps(evaluation.get('correct_answer')), # Correct answer from evaluation
                    user_answer_json=json.dumps(a.get('user_answer')), # User's raw answer
                    is_correct=is_correct,
                    # Combine feedback sources, prioritize feedback obj, then question obj
                    explanation=str(feedback.get('explanation') or question.get('explanation') or 'No explanation available.')[:10000],
                    time_spent_seconds=int(a.get('time_spent') or 0),
                    extra_credit=bool(evaluation.get('extra_credit', False))  # NEW: extra credit assigned flag
                )
                db.session.add(qa)
                saved_answers_count += 1
            except Exception as inner_ex:
                # Log error for the specific answer but continue with others
                print(f"[v1][ERROR] Failed to save individual answer {a.get('question', {}).get('question', 'N/A')}: {inner_ex}")
                continue # Skip this answer

        # Update attempt with weighted score
        attempt.score = weighted_score  # Use weighted score instead of simple count
        
        # Store max_weighted_score in a way we can retrieve it later
        # Since we can't add new columns easily, we'll store it in the attempt's metadata
        # For now, we'll calculate it on-the-fly, but for better accuracy, we could add a column
        # For percentage calculations, we'll use max_weighted_score if > 0, otherwise fallback to total_questions * 2 (medium avg)
        
        db.session.commit()
        
        # Store max_weighted_score in a comment/metadata field if available
        # For now, we'll calculate it dynamically when needed
        print(f"[v1][INFO] Saved attempt ID {attempt.id} with {saved_answers_count}/{len(answers)} answers. Weighted Score: {weighted_score}/{max_weighted_score}, Simple Score: {correct_count}/{total_questions_int} for user {user_id}. Topic: '{topic}'")
        
        # Update leaderboard after successful quiz save
        update_leaderboard(user_id, weighted_score)
        
        return jsonify({'success': True, 'message': f'Quiz attempt saved successfully for topic: {topic}', 'attempt_id': attempt.id, 'weighted_score': weighted_score})

    except Exception as e:
        db.session.rollback() # Rollback the whole transaction on major error
        print(f"[v1][ERROR] Failed to save quiz attempt: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'message': 'Failed to save quiz attempt due to a server error.'}), 500


@app.route('/api/history')
@login_required
def get_history():
    try:
        user_id = get_current_user_id() or session.get('user_id')
        if not user_id:
            return jsonify({'success': False, 'message': 'Authentication error. Please log in again.'}), 401
            
        attempts = QuizAttempt.query.filter_by(user_id=user_id).order_by(QuizAttempt.completed_at.desc()).limit(10).all()

        history = []
        for attempt in attempts:
            max_weighted = calculate_max_weighted_score_from_attempt(attempt)
            percentage = round((attempt.score / max_weighted * 100), 1) if max_weighted > 0 else (
                round((attempt.score / attempt.total_questions * 100), 1) if attempt.total_questions > 0 else 0
            )
            history.append({
                'topic': attempt.topic,
                'score': attempt.score,
                'total': attempt.total_questions,
                'percentage': percentage,
                'date': attempt.completed_at.strftime('%Y-%m-%d %H:%M')
            })

        return jsonify({'success': True, 'history': history})
    except Exception as e:
       print(f"[v1][ERROR] Error fetching history: {e}")
       return jsonify({'success': False, 'message': 'Could not retrieve quiz history.'}), 500


@app.route('/api/evaluate-answer', methods=['POST'])
@login_required
def evaluate_answer_endpoint():
    data = request.get_json()
    question = data.get('question')
    user_answer = data.get('user_answer') # Can be string, int, list, bool

    if not isinstance(question, dict) or user_answer is None: # Check question is dict
        return jsonify({'success': False, 'message': 'Invalid question or answer format.'}), 400

    try:
        # Assuming evaluate_answer and generate_feedback are robust
        evaluation_result = evaluate_answer(question, user_answer)
        feedback = generate_feedback(question, evaluation_result)

        return jsonify({
            'success': True,
            'evaluation': evaluation_result,
            'feedback': feedback,
        })

    except Exception as e:
        print(f"[v1][ERROR] Error in evaluate_answer_endpoint: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'success': False,
            'message': f'Error evaluating answer: {str(e)}'
        }), 500
# --- [MODULE 4] Adaptive Learning Engine ---
@app.route('/api/update-difficulty', methods=['POST'])
@login_required
def update_difficulty_endpoint():
    data = request.get_json()
    performance_history = data.get('performance_history', [])
    current_difficulty = data.get('current_difficulty', 'medium')

    if not isinstance(performance_history, list):
         return jsonify({'success': False, 'message': 'Performance history must be a list.'}), 400

    try:
        new_difficulty = update_difficulty(performance_history, current_difficulty)

        return jsonify({
            'success': True,
            'recommended_difficulty': new_difficulty,
            'difficulty_changed': new_difficulty != current_difficulty
        })

    except Exception as e:
        print(f"[v1][ERROR] Error updating difficulty: {e}")
        return jsonify({
            'success': False,
            'message': f'Error updating difficulty: {str(e)}'
        }), 500

@app.route('/api/recommend-type', methods=['POST'])
@login_required
def recommend_type_endpoint():
    """
    [MODULE 4] Stubbed endpoint to recommend the next question type
    based on user's performance history.
    """
    data = request.get_json()
    performance_history = data.get('performance_history', []) # List of booleans

    # Stubbed logic (same as before)
    if len(performance_history) < 3:
        recommended_type = "mcq_single" # Start with basics
    else:
        # Look at last 3 answers
        recent_correct = sum(1 for passed in performance_history[-3:] if passed)
        if recent_correct == 3: # All correct -> harder
            recommended_type = "short_answer"
        elif recent_correct == 0: # All incorrect -> easier
            recommended_type = "true_false"
        else: # Mixed -> default
            recommended_type = "mcq_single"

    return jsonify({
        'success': True,
        'recommended_type': recommended_type
    })


# --- Helper functions ---

def extract_json_array(text: str) -> Optional[List[Dict[str, Any]]]:
    if not text: return None
    text = text.strip()
    # Remove markdown fences first
    text = re.sub(r"^\s*```(?:json)?\s*", "", text, flags=re.IGNORECASE | re.MULTILINE)
    text = re.sub(r"\s*```\s*$", "", text, flags=re.MULTILINE)
    text = text.strip()

    # Normalize quotes
    text = (text
            .replace("\u201c", '"').replace("\u201d", '"')
            .replace("\u2018", "'").replace("\u2019", "'"))

    # Find the main array structure
    start = text.find('[')
    end = -1
    if start != -1:
        depth = 0
        in_string = False
        string_char = ''
        escaped = False
        for i, ch in enumerate(text[start:], start=start):
            if escaped:
                escaped = False
                continue
            if ch == '\\':
                escaped = True
                continue

            if ch in ('"', "'"):
                if in_string and ch == string_char:
                    in_string = False
                elif not in_string:
                    in_string = True
                    string_char = ch
                continue # Skip bracket counting inside strings

            if not in_string:
                if ch == '[':
                    depth += 1
                elif ch == ']':
                    depth -= 1
                    if depth == 0:
                        end = i
                        break

    if start != -1 and end != -1:
        candidate = text[start : end + 1]
    else:
        # Fallback: find first '[' and last ']' if bracket matching failed
        first_bracket = text.find('[')
        last_bracket = text.rfind(']')
        if first_bracket != -1 and last_bracket > first_bracket:
             candidate = text[first_bracket : last_bracket + 1]
        else:
             print("[v1][DEBUG] extract_json_array: Could not find valid array structure.")
             return None # No plausible array found

    # Remove trailing commas before closing braces/brackets more aggressively
    candidate = re.sub(r",\s*([}\]])", r"\1", candidate)
    # Remove trailing comma at the very end if exists
    candidate = re.sub(r",\s*$", "", candidate)

    try:
        data = json.loads(candidate)
        if isinstance(data, list):
            return data
        # Handle cases where the LLM might return a single dict instead of a list
        elif isinstance(data, dict) and 'quiz' in data and isinstance(data['quiz'], list):
             print("[v1][WARN] extract_json_array: LLM returned a dict with 'quiz' key, extracting list.")
             return data['quiz']
        elif isinstance(data, dict):
             print("[v1][WARN] extract_json_array: LLM returned a single dict, wrapping in list.")
             return [data] # Wrap single object in a list if it looks like a question
        else:
             print(f"[v1][DEBUG] extract_json_array: Parsed data is not a list or expected dict: {type(data)}")
             return None
    except json.JSONDecodeError as e:
        print(f"[v1][ERROR] extract_json_array: Final JSON parse failed: {e}. Candidate was: {candidate[:500]}...")
        return None

def sanitize_items(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    sanitized: List[Dict[str, Any]] = []
    if not isinstance(items, list): # Basic check
         print("[v1][WARN] sanitize_items: input 'items' was not a list.")
         return []

    for item_index, it in enumerate(items):
        if not isinstance(it, dict):
            print(f"[v1][WARN] sanitize_items: Skipping non-dict item at index {item_index}.")
            continue
        try:
            question_text = str(it.get("question", "")).strip()
            if not question_text:
                print(f"[v1][WARN] sanitize_items: Skipping item {item_index} due to empty question text.")
                continue

            question_type = str(it.get("question_type", "mcq")).strip().lower()
            explanation = str(it.get("explanation", "")).strip()
            if len(explanation) > 2000:
                explanation = explanation[:1997] + "..."

            difficulty = str(it.get("difficulty_level", "medium")).lower()
            # Validate difficulty (supports Bloom's taxonomy and basic levels)
            bloom_levels = ['remember', 'understand', 'apply', 'analyze', 'evaluate', 'create']
            basic_levels = ['easy', 'medium', 'hard']
            if difficulty not in bloom_levels + basic_levels:
                difficulty = 'medium' # Default

            # --- MCQ Single ---
            if question_type in ["mcq", "mcq_single"]:
                options_raw = it.get("options")
                if not isinstance(options_raw, list) or len(options_raw) < 2:
                     print(f"[v1][WARN] sanitize_items: Skipping MCQ (single) item {item_index} due to invalid options: {options_raw}")
                     continue
                options = [str(o).strip() for o in options_raw if str(o).strip()][:4] # Max 4
                if len(options) < 2: # Need at least two
                     print(f"[v1][WARN] sanitize_items: Skipping MCQ (single) item {item_index} due to < 2 valid options.")
                     continue
                while len(options) < 4: options.append(f"Option {len(options)+1}") # Pad to 4

                ca_raw = it.get("correct_answer")
                ca = 0 # Default
                try:
                     ca = int(ca_raw)
                except (ValueError, TypeError):
                    if isinstance(ca_raw, str):
                        try: ca = options.index(ca_raw.strip())
                        except ValueError: ca = 0 # Fallback
                    else: ca = 0 # Fallback
                ca = max(0, min(len(options) - 1, ca)) # Clamp index

                sanitized.append({
                    "question": question_text, "question_type": "mcq_single",
                    "options": options, "correct_answer": ca,
                    "explanation": explanation or "No explanation provided.",
                    "difficulty_level": difficulty
                })

            # --- MCQ Multiple ---
            elif question_type == "mcq_multiple":
                options_raw = it.get("options")
                if not isinstance(options_raw, list) or len(options_raw) < 2:
                     print(f"[v1][WARN] sanitize_items: Skipping MCQ (multi) item {item_index} due to invalid options.")
                     continue
                options = [str(o).strip() for o in options_raw if str(o).strip()][:4] # Max 4
                if len(options) < 2:
                     print(f"[v1][WARN] sanitize_items: Skipping MCQ (multi) item {item_index} due to < 2 valid options.")
                     continue
                while len(options) < 4: options.append(f"Option {len(options)+1}")

                ca_raw = it.get("correct_answer")
                indices = []
                if isinstance(ca_raw, list):
                    for v in ca_raw:
                        try: idx = int(v)
                        except (ValueError, TypeError):
                           if isinstance(v, str):
                                try: idx = options.index(v.strip())
                                except ValueError: continue # Ignore if text doesn't match
                           else: continue # Ignore non-int, non-str in list
                        if 0 <= idx < len(options): indices.append(idx)
                elif isinstance(ca_raw, (int, str)): # Handle single answer provided for multi
                    try: idx = int(ca_raw)
                    except (ValueError, TypeError):
                         if isinstance(ca_raw, str):
                             try: idx = options.index(ca_raw.strip())
                             except ValueError: idx = -1 # Not found
                         else: idx = -1 # Not int or str
                    if 0 <= idx < len(options): indices = [idx]

                indices = sorted(list(set(indices))) # Dedupe and sort
                if not indices: # Must have at least one correct answer
                     print(f"[v1][WARN] sanitize_items: Skipping MCQ (multi) item {item_index} due to no valid correct answers.")
                     continue

                sanitized.append({
                    "question": question_text, "question_type": "mcq_multiple",
                    "options": options, "correct_answer": indices,
                    "explanation": explanation or "No explanation provided.",
                    "difficulty_level": difficulty
                })

            # --- True/False ---
            elif question_type == "true_false":
                ca_raw = it.get("correct_answer")
                ca_bool = None
                if isinstance(ca_raw, bool): ca_bool = ca_raw
                elif isinstance(ca_raw, str):
                    ca_str = ca_raw.strip().lower()
                    if ca_str in ["true", "t", "1", "yes", "correct"]: ca_bool = True
                    elif ca_str in ["false", "f", "0", "no", "incorrect"]: ca_bool = False
                elif isinstance(ca_raw, int):
                    if ca_raw == 1: ca_bool = True
                    elif ca_raw == 0: ca_bool = False
                if ca_bool is None:
                     print(f"[v1][WARN] sanitize_items: Skipping T/F item {item_index} due to uninterpretable answer: {ca_raw}")
                     continue

                sanitized.append({
                    "question": question_text, "question_type": "true_false",
                    "correct_answer": ca_bool,
                    "explanation": explanation or "No explanation provided.",
                    "difficulty_level": difficulty
                })

            # --- Short Answer / Fill-in-the-Blank ---
            elif question_type in ["short_answer", "fill_in_the_blank"]:
                # Keep original type
                if question_type == "fill_in_the_blank" and "___" not in question_text and "[BLANK]" not in question_text:
                     print(f"[v1][WARN] sanitize_items: Item {item_index} 'fill_in_the_blank' lacks '___' or '[BLANK]'.")

                expected_raw = it.get("correct_answer")
                if expected_raw is None:
                     print(f"[v1][WARN] sanitize_items: Skipping {question_type} item {item_index} due to missing correct answer.")
                     continue
                expected = str(expected_raw).strip()
                if not expected:
                     print(f"[v1][WARN] sanitize_items: Skipping {question_type} item {item_index} due to empty correct answer.")
                     continue

                sanitized.append({
                    "question": question_text, "question_type": question_type, # Use original type
                    "correct_answer": expected,
                    "explanation": explanation or "No explanation provided.",
                    "difficulty_level": difficulty
                })
            else:
                 print(f"[v1][WARN] sanitize_items: Skipping item {item_index} due to unknown type: '{question_type}'")

        except Exception as e:
            print(f"[v1][ERROR] sanitize_items: Unexpected error on item {item_index}: {e}. Item: {it}")
            import traceback; traceback.print_exc()
            continue # Skip problematic item
    return sanitized

# --- Resiliency: Local fallback question bank ---
FALLBACK_QUESTION_BANK: List[Dict[str, Any]] = [
    {
        "id": "fallback_gk_planet",
        "difficulty": "easy",
        "question_type": "mcq_single",
        "question": "Which planet is known as the Red Planet?",
        "options": ["Venus", "Mars", "Jupiter", "Saturn"],
        "correct_answer": 1,
        "explanation": "Mars appears red because of iron oxide (rust) on its surface."
    },
    {
        "id": "fallback_gk_photosynthesis",
        "difficulty": "easy",
        "question_type": "mcq_single",
        "question": "Plants primarily absorb which gas from the atmosphere during photosynthesis?",
        "options": ["Nitrogen", "Oxygen", "Carbon dioxide", "Hydrogen"],
        "correct_answer": 2,
        "explanation": "Plants take in carbon dioxide and release oxygen during photosynthesis."
    },
    {
        "id": "fallback_cs_http",
        "difficulty": "medium",
        "question_type": "mcq_single",
        "question": "In computer science, what does the acronym HTTP stand for?",
        "options": [
            "HyperText Transfer Protocol",
            "High Transmission Text Process",
            "Hyperlink Transfer Procedure",
            "Host Transfer Text Protocol"
        ],
        "correct_answer": 0,
        "explanation": "HTTP stands for HyperText Transfer Protocol and powers communication on the web."
    },
    {
        "id": "fallback_lit_mockingbird",
        "difficulty": "medium",
        "question_type": "mcq_single",
        "question": "Who wrote the novel 'To Kill a Mockingbird'?",
        "options": ["Harper Lee", "Mark Twain", "Toni Morrison", "George Orwell"],
        "correct_answer": 0,
        "explanation": "Harper Lee wrote the Pulitzer Prize-winning novel published in 1960."
    },
    {
        "id": "fallback_math_derivative",
        "difficulty": "hard",
        "question_type": "short_answer",
        "question": "What is the derivative of sin(x) with respect to x?",
        "correct_answer": "cos(x)",
        "explanation": "The derivative of sin(x) is cos(x) according to basic calculus rules."
    },
    {
        "id": "fallback_history_penicillin",
        "difficulty": "hard",
        "question_type": "short_answer",
        "question": "Name the scientist who discovered penicillin in 1928.",
        "correct_answer": "Alexander Fleming",
        "explanation": "Alexander Fleming identified penicillin's antibiotic properties."
    },
    {
        "id": "fallback_geo_pacific",
        "difficulty": "easy",
        "question_type": "true_false",
        "question": "True or False: The Pacific Ocean is the largest ocean on Earth.",
        "correct_answer": True,
        "explanation": "The Pacific Ocean is the largest and deepest of Earth's oceanic divisions."
    },
    {
        "id": "fallback_science_water",
        "difficulty": "medium",
        "question_type": "fill_in_the_blank",
        "question": "Water boils at ____ degrees Celsius at standard atmospheric pressure.",
        "correct_answer": "100",
        "explanation": "At sea level, water boils at 100 degrees Celsius."
    }
]

def build_fallback_question(topic: str, difficulty: str, asked_questions: Optional[List[str]] = None) -> Dict[str, Any]:
    """
    Select a deterministic local question to keep the quiz flowing when AI generation fails.
    """
    normalized_difficulty = (difficulty or 'medium').lower()
    asked_lookup = {q.lower().strip() for q in (asked_questions or []) if isinstance(q, str)}

    candidates = [dict(item) for item in FALLBACK_QUESTION_BANK if item.get('difficulty') == normalized_difficulty]
    if not candidates:
        candidates = [dict(item) for item in FALLBACK_QUESTION_BANK]

    random.shuffle(candidates)

    selected: Optional[Dict[str, Any]] = None
    for candidate in candidates:
        formatted_question = candidate['question']
        if '{topic}' in formatted_question:
            formatted_question = formatted_question.format(topic=topic or 'this topic')
        if formatted_question.lower().strip() not in asked_lookup:
            candidate['question'] = formatted_question
            selected = candidate
            break

    if selected is None:
        # No unseen question available; reuse the first candidate
        selected = candidates[0]
        formatted_question = selected['question']
        if '{topic}' in formatted_question:
            selected['question'] = formatted_question.format(topic=topic or 'this topic')

    # Ensure structure matches expectations downstream
    selected.setdefault('question_type', 'mcq_single')
    if selected['question_type'] in ['mcq_single', 'mcq_multiple']:
        selected.setdefault('options', ["Option 1", "Option 2", "Option 3", "Option 4"])
        if selected['question_type'] == 'mcq_multiple':
            correct = selected.get('correct_answer')
            if not isinstance(correct, list):
                selected['correct_answer'] = [correct] if correct is not None else [0]

    selected.setdefault('explanation', 'No explanation provided.')
    difficulty_level = selected.get('difficulty', normalized_difficulty if normalized_difficulty in ['easy', 'medium', 'hard'] else 'medium')
    selected['difficulty_level'] = difficulty_level
    selected.setdefault('difficulty', difficulty_level)
    selected['source'] = 'fallback_bank'

    return selected

def dedupe_by_question(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen = set()
    result: List[Dict[str, Any]] = []
    for it in items:
        # Use a simplified version of the question text for deduplication
        q_norm = normalize_text(it.get("question", "")) # Use global helper
        if q_norm and q_norm not in seen:
            seen.add(q_norm)
            result.append(it)
    return result

def build_prompt(topic: str, count: int, difficulty: str, distribution: Dict[str, int], context: Optional[str] = None) -> str:
    # Bloom's taxonomy levels
    bloom_levels = ['remember', 'understand', 'apply', 'analyze', 'evaluate', 'create']
    
    # Build difficulty instruction
    difficulty_line = ""
    if difficulty != 'mixed':
        difficulty_lower = difficulty.lower()
        if difficulty_lower in bloom_levels:
            # Bloom's taxonomy instruction
            bloom_descriptions = {
                'remember': 'Remember (recall facts, terms, basic concepts)',
                'understand': 'Understand (explain, interpret, summarize)',
                'apply': 'Apply (use knowledge in new situations, solve problems)',
                'analyze': 'Analyze (break down, compare, distinguish)',
                'evaluate': 'Evaluate (judge, critique, justify)',
                'create': 'Create (design, construct, produce)'
            }
            difficulty_line = f"Questions should target **Bloom's Taxonomy level: {bloom_descriptions.get(difficulty_lower, difficulty.capitalize())}**.\n"
        else:
            # Basic difficulty instruction
            difficulty_line = f"Overall difficulty level should be around: {difficulty.capitalize()}.\n"
    context_line = ""
    if context:
        context_preview = json.dumps(context[:2500]) # Use json.dumps for safety
        context_line = f"Generate questions BASED **SOLELY** ON THE FOLLOWING TEXTUAL CONTEXT:\n<context>\n{context_preview}\n</context>\n\n"

    mcq_s = distribution.get("mcq_single", 0)
    mcq_m = distribution.get("mcq_multiple", 0)
    tf = distribution.get("true_false", 0)
    sa = distribution.get("short_answer", 0)
    fib = distribution.get("fill_in_the_blank", 0)

    total_requested = mcq_s + mcq_m + tf + sa + fib
    if count > 0 and total_requested == 0:
         mcq_s = count # Default to MCQ if distribution failed

    return f"""Please generate exactly {count} quiz questions about the topic "{topic}".
{context_line}
Strictly adhere to the following distribution of question types:
- Multiple Choice (single correct answer): {mcq_s} questions (type: "mcq_single")
- Multiple Choice (multiple correct answers): {mcq_m} questions (type: "mcq_multiple")
- True/False: {tf} questions (type: "true_false")
- Short Answer: {sa} questions (type: "short_answer")
- Fill-in-the-Blank: {fib} questions (type: "fill_in_the_blank")

**Output Format:** Respond **ONLY** with a valid JSON array of question objects. Do not include any text before or after the JSON array. Do not use markdown code fences (like ```json).

Each object in the JSON array must follow this exact schema:
{{
  "question": "The full text of the question?",
  "question_type": "(must be one of: mcq_single, mcq_multiple, true_false, short_answer, fill_in_the_blank)",
  "options": ["Option A", "Option B", "Option C", "Option D"],  // REQUIRED for mcq_single and mcq_multiple ONLY. Exactly 4 options.
  "correct_answer": (value depends on question_type), // mcq_single: index (0-3), mcq_multiple: array of indices [1, 3], true_false: boolean (true/false), short_answer/fill_in_the_blank: string
  "explanation": "A concise explanation (around 50-100 words) justifying the correct answer and explaining relevant concepts.",
  "difficulty_level": "(must be one of: remember, understand, apply, analyze, evaluate, create, OR easy, medium, hard)" // Bloom's taxonomy level preferred, or basic difficulty.
}}

**Specific Rules:**
1.  **JSON ONLY:** The entire response must be a single JSON array `[...]`.
2.  **Schema Compliance:** Every field is mandatory (except 'options' for non-MCQ types).
3.  **MCQ Options:** MCQs must have exactly 4 distinct string options.
4.  **Fill-in-the-Blank:** The "question" text for "fill_in_the_blank" *must* contain a placeholder like '___' or '[BLANK]'.
5.  **Correct Answers:** Ensure `correct_answer` format matches `question_type`. For `mcq_multiple`, provide an array even if only one answer is correct (e.g., `[2]`). For `true_false`, use actual booleans `true` or `false`.
6.  **Explanations:** Provide clear and helpful explanations.
7.  **Difficulty:** Use **Bloom's Taxonomy levels** (remember, understand, apply, analyze, evaluate, create) when possible, or basic levels (easy, medium, hard) as fallback. {difficulty_line}
8.  **Context:** If context was provided, base questions *strictly* on that text.

Generate the JSON array now.
"""

def choose_type_distribution(count: int) -> Dict[str, int]:
    if count <= 0: return {}
    # Updated weights: 50% MCQ total (35% single + 15% multiple), 50% other types
    weights = {
        "mcq_single": 0.35,        # 35% - Single choice MCQ
        "mcq_multiple": 0.15,      # 15% - Multiple choice MCQ (Total MCQ: 50%)
        "true_false": 0.20,        # 20% - True/False
        "fill_in_the_blank": 0.15, # 15% - Fill-in-the-blank
        "short_answer": 0.15,      # 15% - Short answer (Total other: 50%)
    }
    
    # Normalize weights in case they don't sum to 1.0 (like yours, which sum to 1.3)
    total_weight = sum(weights.values())
    if total_weight == 0: return {"mcq_single": count} # Fallback
    
    alloc = {k: int(round(count * (w / total_weight))) for k, w in weights.items()}

    current_sum = sum(alloc.values())
    delta = count - current_sum

    order = ["mcq_single", "mcq_multiple", "true_false", "fill_in_the_blank", "short_answer"] # Prioritize MCQs
    if delta > 0:
        for i in range(delta): alloc[order[i % len(order)]] += 1
    elif delta < 0:
        for key in reversed(order):
            while delta < 0 and alloc[key] > 0:
                alloc[key] -= 1; delta += 1
    
    # Final check
    final_sum = sum(alloc.values())
    if final_sum != count:
        alloc['mcq_single'] += (count - final_sum)

    return {k: v for k, v in alloc.items() if v > 0} # Filter zero-count types


# --- Global Helper Functions ---
def normalize_text(s: str) -> str:
    """Lowercase, strip, and collapse whitespace."""
    return re.sub(r'\s+', ' ', str(s).strip().lower())

def similarity(a: str, b: str) -> float:
    """Calculate similarity ratio between two strings."""
    return difflib.SequenceMatcher(None, a, b).ratio()
# --- End Helper Functions ---


def evaluate_answer(question: Dict[str, Any], user_answer: Any) -> Dict[str, Any]:
    """
    Evaluates the user's answer against the correct answer.
    This is the complete and correct version.
    """
    question_type = str(question.get('question_type', 'mcq_single')).strip().lower()
    correct_answer = question.get('correct_answer') # Ground truth

    # Default result structure
    result = {
        'is_correct': False,
        'feedback': 'Evaluation failed.',
        'question_type': question_type,
        'correct_answer': correct_answer,
        'user_answer_parsed': user_answer
    }

    try:
        # --- MCQ Single Choice ---
        if question_type in ['mcq', 'mcq_single']:
            options = question.get('options', [])
            user_index = -1; correct_index = -1
            try: user_index = int(user_answer)
            except (ValueError, TypeError, AttributeError): pass
            try: correct_index = int(correct_answer)
            except (ValueError, TypeError, AttributeError): pass

            result['user_answer_parsed'] = user_index
            result['correct_answer'] = correct_index

            if user_index == correct_index and 0 <= correct_index < len(options):
                result['is_correct'] = True
                result['feedback'] = "Correct!"
            elif 0 <= correct_index < len(options):
                 result['feedback'] = f"Incorrect. The correct answer was {chr(65 + correct_index)}: {options[correct_index]}"
            else:
                 result['feedback'] = "Incorrect. Could not determine the correct option."

        # --- MCQ Multiple Choice ---
        elif question_type == 'mcq_multiple':
             options = question.get('options', [])
             user_indices = []
             if isinstance(user_answer, list):
                 for ans in user_answer:
                     try: idx = int(ans);
                     except (ValueError, TypeError): continue
                     if 0 <= idx < len(options): user_indices.append(idx)
             user_indices = sorted(list(set(user_indices)))
             result['user_answer_parsed'] = user_indices

             correct_indices = []
             if isinstance(correct_answer, list):
                 for ans in correct_answer:
                      try: idx = int(ans)
                      except (ValueError, TypeError): continue
                      if 0 <= idx < len(options): correct_indices.append(idx)
             correct_indices = sorted(list(set(correct_indices)))
             result['correct_answer'] = correct_indices

             if user_indices == correct_indices and correct_indices:
                 result['is_correct'] = True
                 result['feedback'] = "Correct!"
             else:
                 pretty_correct = ', '.join(chr(65 + i) for i in correct_indices)
                 result['feedback'] = f"Incorrect. The correct option(s) were: {pretty_correct}" if pretty_correct else "Incorrect."

        # --- True/False ---
        elif question_type == 'true_false':
            user_bool = None
            if isinstance(user_answer, bool): user_bool = user_answer
            elif isinstance(user_answer, str):
                user_str = user_answer.strip().lower()
                if user_str in ['true', 't', '1', 'yes']: user_bool = True
                elif user_str in ['false', 'f', '0', 'no']: user_bool = False
            result['user_answer_parsed'] = user_bool

            correct_bool = None
            if isinstance(correct_answer, bool): correct_bool = correct_answer
            elif isinstance(correct_answer, str):
                 correct_str = correct_answer.strip().lower()
                 if correct_str == 'true': correct_bool = True
                 elif correct_str == 'false': correct_bool = False
            elif isinstance(correct_answer, int):
                 correct_bool = (correct_answer == 1)
            result['correct_answer'] = correct_bool

            if user_bool == correct_bool and correct_bool is not None:
                result['is_correct'] = True
                result['feedback'] = "Correct!"
            elif correct_bool is not None:
                 result['feedback'] = f"Incorrect. The correct answer was: {'True' if correct_bool else 'False'}"
            else:
                 result['feedback'] = "Incorrect. Could not determine correct answer."

        # --- Short Answer & Fill in the Blank ---
        elif question_type in ['short_answer', 'fill_in_the_blank']:
            # Uses GLOBAL helper functions
            if not isinstance(user_answer, str) or correct_answer is None:
                 result['feedback'] = f"Incorrect. Expected text. Correct: {correct_answer}"
            else:
                user_norm = normalize_text(user_answer)
                correct_norm = normalize_text(str(correct_answer))
                sim = similarity(user_norm, correct_norm)
                threshold = 0.85 # Similarity threshold
                is_correct = sim >= threshold
                result['is_correct'] = is_correct
                result['similarity'] = round(sim, 3)

                if is_correct:
                    result['feedback'] = "Correct!"
                elif sim > 0.6:
                    result['feedback'] = f"Close! The expected answer was: '{correct_answer}'"
                else:
                    result['feedback'] = f"Incorrect. The expected answer was: '{correct_answer}'"

        # --- Unknown Type ---
        else:
            result['feedback'] = f"Cannot evaluate unknown question type: {question_type}"

    except Exception as e:
       print(f"[v1][ERROR] Exception during evaluate_answer: {e}")
       result['feedback'] = f"An error occurred during evaluation: {e}"
       result['is_correct'] = False # Ensure correctness is false on error

    return result

def generate_feedback(question: Dict[str, Any], evaluation_result: Dict[str, Any]) -> Dict[str, Any]:
    is_correct = evaluation_result.get('is_correct', False)
    explanation = question.get('explanation', 'No explanation provided.')
    status_icon = "✅" if is_correct else "❌"
    status_text = "Correct!" if is_correct else "Incorrect"
    hint = ""
    if not is_correct:
        hint = f"💡 {evaluation_result.get('feedback', 'Check the correct answer.')}"
    return {
        'status_icon': status_icon, 'status_text': status_text,
        'explanation': explanation, 'hint': hint, 'is_correct': is_correct
    }

def update_difficulty(performance_history: List[bool], current_difficulty: str) -> str:
    """Update difficulty based on performance. Supports both Bloom's taxonomy and basic difficulty."""
    new_difficulty = current_difficulty
    history_len = len(performance_history)
    difficulty_lower = current_difficulty.lower()
    
    # Bloom's taxonomy progression (bottom-up)
    bloom_levels = ['remember', 'understand', 'apply', 'analyze', 'evaluate', 'create']
    
    # Basic difficulty progression
    if difficulty_lower in bloom_levels:
        # Bloom's taxonomy adaptive logic
        current_index = bloom_levels.index(difficulty_lower)
        
        if history_len >= 3 and all(performance_history[-3:]): # 3 correct streak -> move up
            if current_index < len(bloom_levels) - 1:
                new_difficulty = bloom_levels[current_index + 1]
                print(f"[v1] ADAPT: {difficulty_lower.capitalize()} -> {new_difficulty.capitalize()}")
        elif history_len >= 2 and not any(performance_history[-2:]): # 2 incorrect streak -> move down
            if current_index > 0:
                new_difficulty = bloom_levels[current_index - 1]
                print(f"[v1] ADAPT: {difficulty_lower.capitalize()} -> {new_difficulty.capitalize()}")
    else:
        # Basic difficulty adaptive logic (backward compatibility)
        if history_len >= 3 and all(performance_history[-3:]): # 3 correct streak
            if difficulty_lower == 'easy': 
                new_difficulty = 'medium'
                print("[v1] ADAPT: Easy -> Medium")
            elif difficulty_lower == 'medium': 
                new_difficulty = 'hard'
                print("[v1] ADAPT: Medium -> Hard")
        elif history_len >= 2 and not any(performance_history[-2:]): # 2 incorrect streak
            if difficulty_lower == 'hard': 
                new_difficulty = 'medium'
                print("[v1] ADAPT: Hard -> Medium")
            elif difficulty_lower == 'medium': 
                new_difficulty = 'easy'
                print("[v1] ADAPT: Medium -> Easy")

    return new_difficulty

# --- Short Answer Grading ---
def build_short_answer_prompt(question_text: str, expected_answer: str, student_answer: str, threshold: int = 60) -> str:
     return (
        "You are a fair grading assistant for short answers.\n"
        "Compare the student's answer to the expected answer based on meaning and key terms.\n"
        "Return **ONLY** valid JSON with keys: {\"yes_no\": \"Yes|No\", \"score\": 0-100, \"explanation\": \"Brief reason for score.\"}.\n"
        f"Question: {question_text}\n"
        f"Expected Answer: {expected_answer}\n"
        f"Student Answer: {student_answer}\n"
        f"Consider the student answer correct ('Yes') if it captures the core meaning. Score >= {threshold} means 'Yes'."
     )

def groq_grade_short_answer(question_text: str, expected_answer: str, student_answer: str, threshold: int = 60) -> Dict[str, Any]:
    default_result = {'yes_no': 'No', 'score': 0, 'explanation': 'AI grading failed or unavailable.'}
    try:
        groq_client = get_groq_client()
    except ValueError as e:
        print(f"[v1][WARN] groq_grade_short_answer: Cannot get Groq client ({e}), falling back.")
        # Fallback uses GLOBAL functions
        user_norm = normalize_text(student_answer)
        exp_norm = normalize_text(expected_answer)
        sim = similarity(user_norm, exp_norm)
        score = int(round(sim * 100))
        return { 'yes_no': 'Yes' if score >= threshold else 'No', 'score': score, 'explanation': f'Local similarity fallback ({round(sim, 2)})' }

    prompt = build_short_answer_prompt(question_text, expected_answer, student_answer, threshold)
    try:
        response = groq_client.chat.completions.create(
            model="llama-3.1-8b-instant", messages=[{"role": "user", "content": prompt}],
            temperature=0.1, max_tokens=150,
        )
        
        # Check if response has choices
        if not response.choices or len(response.choices) == 0:
            return jsonify({'success': False, 'message': 'AI service returned empty response.'}), 500
            
        content = (response.choices[0].message.content or '').strip()
        json_match = re.search(r"\{[\s\S]*\}", content)
        if json_match:
            try:
                obj = json.loads(json_match.group(0))
                yes_no = str(obj.get('yes_no', 'No')).strip().lower()
                score = int(obj.get('score', 0))
                explanation = str(obj.get('explanation', 'No explanation.')).strip()[:300]
                score = max(0, min(100, score))
                final_yes_no = 'Yes' if (yes_no in ['yes', 'y', 'true', '1'] or score >= threshold) else 'No'
                return { 'yes_no': final_yes_no, 'score': score, 'explanation': explanation }
            except (json.JSONDecodeError, ValueError, TypeError) as parse_err:
                 print(f"[v1][ERROR] groq_grade_short_answer: Parse failed: {parse_err}. Content: {content}")
                 return default_result
        else:
            print(f"[v1][ERROR] groq_grade_short_answer: No JSON object found. Content: {content}")
            return default_result
    except Exception as api_err:
        print(f"[v1][ERROR] groq_grade_short_answer: API call failed: {api_err}")
        return default_result

@app.route('/api/grade-short-answer', methods=['POST'])
@login_required
def grade_short_answer():
    data = request.get_json()
    question = data.get('question', '')
    expected = data.get('expected_answer', '')
    student = data.get('student_answer', '')
    threshold = int(data.get('threshold', 75)) # AI grader threshold

    if not question or not expected or student is None:
        return jsonify({'success': False, 'message': 'Missing question, expected answer, or student answer'}), 400

    # 1. Try fast local evaluation first
    local_eval = evaluate_answer( {"question_type": "short_answer", "correct_answer": expected}, student )
    if local_eval['is_correct']:
        print("[v1][INFO] Short answer graded as correct by local similarity.")
        return jsonify({'success': True, 'result': {
            'yes_no': 'Yes',
            'score': int(local_eval.get('similarity', 1.0) * 100),
            'explanation': 'Local similarity check passed.'
        }})

    # 2. If local eval fails, use AI grader
    print("[v1][INFO] Local similarity check failed or borderline, escalating to Groq...")
    ai_result = groq_grade_short_answer(question, expected, student, threshold)
    return jsonify({'success': True, 'result': ai_result})

# --- Analytics Routes ---
@app.route('/analytics')
@login_required
def analytics():
    return render_template('analytics.html')

@app.route('/api/analytics/summary')
@login_required
def analytics_summary():
    user_id = session['user_id']
    try:
        attempts = QuizAttempt.query.filter_by(user_id=user_id).all()
        if not attempts:
            return jsonify({'success': True, 'data': {'total_quizzes': 0, 'total_questions': 0, 'accuracy': 0, 'avg_time': 0}})

        total_quizzes = len(attempts)
        total_questions_attempted = sum(attempt.total_questions for attempt in attempts)
        # Calculate accuracy based on weighted scores vs max weighted scores
        total_weighted_score = 0
        total_max_weighted_score = 0
        for attempt in attempts:
            max_weighted = calculate_max_weighted_score_from_attempt(attempt)
            total_weighted_score += attempt.score
            total_max_weighted_score += max_weighted
        
        # Use correct count from answers for accuracy calculation
        total_correct_answers = db.session.query(db.func.count(QuizAnswer.id)).join(QuizAttempt).filter(
            QuizAttempt.user_id == user_id,
            QuizAnswer.is_correct == True
        ).scalar() or 0
        
        total_answers = db.session.query(db.func.count(QuizAnswer.id)).join(QuizAttempt).filter(
            QuizAttempt.user_id == user_id
        ).scalar() or 0
        
        accuracy = round((total_correct_answers / total_answers * 100) if total_answers > 0 else 0, 1)

        total_time_all_questions = db.session.query(db.func.sum(QuizAnswer.time_spent_seconds)).join(QuizAttempt).filter(QuizAttempt.user_id == user_id).scalar() or 0
        total_questions_answered_db = db.session.query(db.func.count(QuizAnswer.id)).join(QuizAttempt).filter(QuizAttempt.user_id == user_id).scalar() or 0
        avg_time = round((total_time_all_questions / total_questions_answered_db) if total_questions_answered_db > 0 else 0, 1)

        return jsonify({'success': True, 'data': {
            'total_quizzes': total_quizzes, 'total_questions': total_questions_attempted,
            'accuracy': accuracy, 'avg_time': avg_time,
        }})
    except Exception as e:
        print(f"[v1][ERROR] Error in analytics_summary: {e}"); return jsonify({'success': False, 'message': 'Could not load summary data.'}), 500

@app.route('/api/analytics/attempts')
@login_required
def analytics_attempts():
    user_id = session['user_id']
    try:
        # Query params
        page = int(request.args.get('page', 1))
        per_page = min(max(int(request.args.get('per_page', 20)), 1), 50)
        sort_by = (request.args.get('sort_by') or 'date').lower()
        order = (request.args.get('order') or 'desc').lower()
        topic_filter = (request.args.get('topic') or '').strip()

        query = QuizAttempt.query.filter_by(user_id=user_id)

        if topic_filter:
            query = query.filter(QuizAttempt.topic.ilike(f"%{topic_filter}%"))

        # Sorting
        if sort_by in ['topic', 'score', 'total_questions']:
            sort_col = getattr(QuizAttempt, sort_by)
        elif sort_by in ['percentage', 'grade']:
            # derive via score/total; fallback to date order after fetching
            sort_col = QuizAttempt.completed_at
        else:
            # date
            sort_col = QuizAttempt.completed_at

        sort_col = sort_col.desc() if order == 'desc' else sort_col.asc()
        base_query = query.order_by(sort_col)

        total = base_query.count()
        items = base_query.offset((page - 1) * per_page).limit(per_page).all()

        attempts_data = []
        for attempt in items:
            max_weighted = calculate_max_weighted_score_from_attempt(attempt)
            percentage = round((attempt.score / max_weighted * 100), 1) if max_weighted > 0 else (
                round((attempt.score / attempt.total_questions * 100), 1) if attempt.total_questions > 0 else 0
            )
            attempts_data.append({
                'id': attempt.id,
                'topic': attempt.topic,
                'score': attempt.score,
                'total_questions': attempt.total_questions,
                'percentage': percentage,
                'completed_at': attempt.completed_at.strftime('%Y-%m-%d %H:%M'),
                'grade': get_grade(percentage)
            })

        # If sorting by derived fields, sort in-memory
        if sort_by == 'percentage':
            attempts_data.sort(key=lambda a: a['percentage'], reverse=(order == 'desc'))
        if sort_by == 'grade':
            # Grade order A+, A, B, C, D, F
            grade_rank = {'A+': 6, 'A': 5, 'B': 4, 'C': 3, 'D': 2, 'F': 1}
            attempts_data.sort(key=lambda a: grade_rank.get(a['grade'], 0), reverse=(order == 'desc'))

        return jsonify({'success': True, 'attempts': attempts_data, 'page': page, 'per_page': per_page, 'total': total})
    except Exception as e:
        print(f"[v1][ERROR] Error in analytics_attempts: {e}"); return jsonify({'success': False, 'message': 'Could not load recent attempts.'}), 500
@app.route('/api/analytics/attempt/<int:attempt_id>')
@login_required
def analytics_attempt_detail(attempt_id):
    user_id = session['user_id']
    try:
        attempt = QuizAttempt.query.filter_by(id=attempt_id, user_id=user_id).first_or_404()
        answers = QuizAnswer.query.filter_by(attempt_id=attempt_id).order_by(QuizAnswer.id).all()
        answers_data = []
        for answer in answers:
            try:
                options = json.loads(answer.options_json) if answer.options_json else None
                correct_answer = json.loads(answer.correct_answer_json) if answer.correct_answer_json is not None else None
                user_answer = json.loads(answer.user_answer_json) if answer.user_answer_json is not None else None
            except (json.JSONDecodeError, TypeError): options, correct_answer, user_answer = "Error", "Error", "Error"

            answers_data.append({
                'question_text': answer.question_text, 'question_type': answer.question_type, 'options': options,
                'correct_answer': correct_answer, 'user_answer': user_answer, 'is_correct': answer.is_correct,
                'explanation': answer.explanation, 'time_spent': answer.time_spent_seconds
            })
        return jsonify({'success': True, 'attempt': {
            'id': attempt.id, 'topic': attempt.topic, 'score': attempt.score, 'total_questions': attempt.total_questions,
            'completed_at': attempt.completed_at.strftime('%Y-%m-%d %H:%M'), 'answers': answers_data
        }})
    except Exception as e:
        print(f"[v1][ERROR] Error in analytics_attempt_detail for ID {attempt_id}: {e}"); return jsonify({'success': False, 'message': 'Could not load attempt details.'}), 500

@app.route('/api/analytics/leaderboard')
@login_required
def analytics_leaderboard():
    user_id = session['user_id']
    try:
        attempts = QuizAttempt.query.filter_by(user_id=user_id).all()
        if not attempts: return jsonify({'success': True, 'leaderboard': []})
        user_scores = []
        for attempt in attempts:
            if attempt.total_questions > 0:
                max_weighted = calculate_max_weighted_score_from_attempt(attempt)
                score_percentage = (attempt.score / max_weighted * 100) if max_weighted > 0 else (
                    (attempt.score / attempt.total_questions * 100) if attempt.total_questions > 0 else 0
                )
                user_scores.append({
                    'topic': attempt.topic, 'score_percentage': round(score_percentage, 1),
                    'score': attempt.score, 'total_questions': attempt.total_questions,
                    'completed_at': attempt.completed_at.strftime('%Y-%m-%d %H:%M'), 'grade': get_grade(score_percentage)
                })
        user_scores.sort(key=lambda x: (x['score_percentage'], x['completed_at']), reverse=True)
        return jsonify({'success': True, 'leaderboard': user_scores[:5]}) # Top 5 personal
    except Exception as e:
        print(f"[v1][ERROR] Error in analytics_leaderboard: {e}"); return jsonify({'success': False, 'message': 'Could not load personal bests.'}), 500

@app.route('/api/analytics/charts')
@login_required
def analytics_charts():
    user_id = session['user_id']
    try:
        attempts = QuizAttempt.query.filter_by(user_id=user_id).order_by(QuizAttempt.completed_at.asc()).all()
        score_ranges = {'0-20': 0, '21-40': 0, '41-60': 0, '61-80': 0, '81-100': 0}
        subject_performance = {}
        progress_over_time = []
        if not attempts:
             return jsonify({'success': True, 'charts': {'score_distribution': score_ranges, 'subject_performance': {}, 'progress_over_time': []}})

        for attempt in attempts:
            if attempt.total_questions > 0:
                max_weighted = calculate_max_weighted_score_from_attempt(attempt)
                percentage = (attempt.score / max_weighted * 100) if max_weighted > 0 else (
                    (attempt.score / attempt.total_questions * 100) if attempt.total_questions > 0 else 0
                )
                if percentage <= 20: score_ranges['0-20'] += 1
                elif percentage <= 40: score_ranges['21-40'] += 1
                elif percentage <= 60: score_ranges['41-60'] += 1
                elif percentage <= 80: score_ranges['61-80'] += 1
                else: score_ranges['81-100'] += 1
                topic = attempt.topic
                if topic not in subject_performance: subject_performance[topic] = {'total': 0, 'correct': 0}
                subject_performance[topic]['total'] += attempt.total_questions
                subject_performance[topic]['correct'] += attempt.score
                progress_over_time.append({'date': attempt.completed_at.strftime('%Y-%m-%d'), 'score': round(percentage, 1)})
        subject_data = {topic: round((data['correct'] / data['total'] * 100) if data['total'] > 0 else 0, 1) for topic, data in subject_performance.items()}
        MAX_PROGRESS_POINTS = 15
        if len(progress_over_time) > MAX_PROGRESS_POINTS: progress_over_time = progress_over_time[-MAX_PROGRESS_POINTS:]
        return jsonify({'success': True, 'charts': {'score_distribution': score_ranges, 'subject_performance': subject_data, 'progress_over_time': progress_over_time}})
    except Exception as e:
        print(f"[v1][ERROR] Error in analytics_charts: {e}"); return jsonify({'success': False, 'message': 'Could not load chart data.'}), 500

@app.route('/api/quiz-attempt/<int:attempt_id>')
@login_required
def get_quiz_attempt_details(attempt_id):
    user_id = session['user_id']
    try:
        # Verify the attempt belongs to the current user
        attempt = QuizAttempt.query.filter_by(id=attempt_id, user_id=user_id).first()
        if not attempt:
            return jsonify({'success': False, 'message': 'Quiz attempt not found.'}), 404
        
        # Get all answers for this attempt
        answers = QuizAnswer.query.filter_by(attempt_id=attempt_id).order_by(QuizAnswer.id).all()
        questions_data = []
        
        for answer in answers:
            try:
                options = json.loads(answer.options_json) if answer.options_json else None
                correct_answer = json.loads(answer.correct_answer_json) if answer.correct_answer_json is not None else None
                user_answer = json.loads(answer.user_answer_json) if answer.user_answer_json is not None else None
            except (json.JSONDecodeError, TypeError): 
                options, correct_answer, user_answer = "Error", "Error", "Error"

            questions_data.append({
                'question_text': answer.question_text,
                'question_type': answer.question_type,
                'options': options,
                'correct_answer': correct_answer,
                'user_answer': user_answer,
                'is_correct': answer.is_correct,
                'explanation': answer.explanation,
                'time_spent': answer.time_spent_seconds
            })
        
        # Calculate max weighted score for accurate percentage
        max_weighted = calculate_max_weighted_score_from_attempt(attempt)
        percentage = round((attempt.score / max_weighted * 100), 1) if max_weighted > 0 else (
            round((attempt.score / attempt.total_questions * 100), 1) if attempt.total_questions > 0 else 0
        )
        
        return jsonify({
            'success': True, 
            'attempt': {
                'id': attempt.id,
                'topic': attempt.topic,
                'score': attempt.score,
                'total_questions': attempt.total_questions,
                'max_weighted_score': max_weighted,  # Include max weighted score for display
                'percentage': percentage,
                'completed_at': attempt.completed_at.strftime('%Y-%m-%d %H:%M'),
                'questions': questions_data
            }
        })
    except Exception as e: 
        print(f"[ERROR] Error getting quiz attempt details: {e}")
        return jsonify({'success': False, 'message': 'Could not load quiz attempt details.'}), 500

@app.route('/api/analytics/all-questions')
@login_required
def analytics_all_questions():
     user_id = session['user_id']
     try:
         all_answers = db.session.query(QuizAnswer, QuizAttempt).join(QuizAttempt, QuizAnswer.attempt_id == QuizAttempt.id).filter(QuizAttempt.user_id == user_id).order_by(QuizAttempt.completed_at.desc(), QuizAnswer.id.asc()).all()
         questions_data = []
         for answer, attempt in all_answers:
             try:
                 options = json.loads(answer.options_json) if answer.options_json else None
                 correct_answer = json.loads(answer.correct_answer_json) if answer.correct_answer_json is not None else None
                 user_answer = json.loads(answer.user_answer_json) if answer.user_answer_json is not None else None
             except (json.JSONDecodeError, TypeError): options, correct_answer, user_answer = "Parse Error", "Parse Error", "Parse Error"
             questions_data.append({
                 'attempt_id': attempt.id, 'topic': attempt.topic, 'completed_at': attempt.completed_at.strftime('%Y-%m-%d %H:%M'),
                 'question_text': answer.question_text, 'question_type': answer.question_type, 'options': options,
                 'correct_answer': correct_answer, 'user_answer': user_answer, 'is_correct': answer.is_correct,
                 'explanation': answer.explanation, 'time_spent': answer.time_spent_seconds
             })
         return jsonify({'success': True, 'total_questions': len(questions_data), 'questions': questions_data})
     except Exception as e:
        print(f"[v1][ERROR] Error in analytics_all_questions: {e}"); return jsonify({'success': False, 'message': 'Could not load all questions data.'}), 500

# --- AI Feedback Route ---
@app.route('/api/generate-feedback', methods=['POST'])
@login_required
def generate_ai_feedback():
    data = request.get_json(); topic = data.get('topic', 'General Knowledge'); score = data.get('score', 0); total_questions = data.get('total_questions', 1); incorrect_questions_text = data.get('incorrect_questions', [])
    if total_questions <= 0: return jsonify({'success': True, 'feedback': generate_basic_feedback(0, 1, topic)}) # Fallback
    try: score = int(score); total_questions = int(total_questions)
    except (ValueError, TypeError): return jsonify({'success': False, 'message': 'Score and total must be numbers.'}), 400

    try:
        groq_client = get_groq_client()
        percentage = round((score / total_questions) * 100) if total_questions > 0 else 0
        prompt = f"""Act as an encouraging educational tutor. A student completed a quiz on "{topic}".
Score: {score}/{total_questions} ({percentage}%)
Based *only* on the score and topic, provide concise, supportive feedback.
If available, consider these missed questions for context (limit 3): {json.dumps(incorrect_questions_text[:3] if incorrect_questions_text and len(incorrect_questions_text) > 0 else []) if incorrect_questions_text else 'None provided'}
**Response Format:** Return **ONLY** valid JSON with these exact keys: "encouragement", "weak_areas", "study_tips", "motivation".
**Constraints:** Keep total feedback < 150 words. Be positive. Output *only* the JSON object."""

        response = groq_client.chat.completions.create(model="llama-3.1-8b-instant", messages=[{"role": "user", "content": prompt}], temperature=0.7, max_tokens=350)
        
        # Check if response has choices
        if not response.choices or len(response.choices) == 0:
            return jsonify({'success': False, 'message': 'AI service returned empty response for feedback.'}), 500
            
        content = response.choices[0].message.content or ""
        print(f"[v1][DEBUG] AI Feedback Raw: {content[:300]}...")
        feedback_data = None; json_match = re.search(r"\{[\s\S]*\}", content)
        if json_match:
            try:
                feedback_data = json.loads(json_match.group(0))
                if not all(k in feedback_data for k in ["encouragement", "weak_areas", "study_tips", "motivation"]):
                    print("[v1][WARN] AI Feedback JSON missing keys."); feedback_data = None
            except json.JSONDecodeError as json_err: print(f"[v1][ERROR] AI Feedback JSON parse failed: {json_err}."); feedback_data = None
        else: print("[v1][WARN] No JSON object in AI Feedback.")
        if feedback_data is None: print("[v1][INFO] Falling back to basic feedback."); feedback_data = generate_basic_feedback(score, total_questions, topic)
        return jsonify({'success': True, 'feedback': feedback_data})
    except ValueError as ve: print(f"[v1][ERROR] AI Feedback config error: {ve}"); return jsonify({'success': True, 'feedback': generate_basic_feedback(score, total_questions, topic)}) # Fallback
    except Exception as e: print(f"[v1][ERROR] Unexpected error generating AI feedback: {e}"); import traceback; traceback.print_exc(); return jsonify({'success': True, 'feedback': generate_basic_feedback(score, total_questions, topic)})

def generate_basic_feedback(score, total_questions, topic):
    percentage = round((score / total_questions) * 100) if total_questions > 0 else 0
    if percentage >= 90: return {"encouragement": f"Excellent work on {topic}! ({percentage}%)", "weak_areas": "Strong grasp!", "study_tips": "Explore advanced concepts.", "motivation": "Keep mastering! 🎉"}
    elif percentage >= 75: return {"encouragement": f"Great job on {topic}! ({percentage}%)", "weak_areas": "Review missed Qs.", "study_tips": "Focus on explanations.", "motivation": "Keep practicing! 💪"}
    elif percentage >= 50: return {"encouragement": f"Good effort on {topic}! ({percentage}%)", "weak_areas": "Review missed topics.", "study_tips": "Re-read material.", "motivation": "Making progress! 📚"}
    else: return {"encouragement": f"Thanks for trying {topic}!", "weak_areas": "Focus on fundamentals.", "study_tips": "Review explanations.", "motivation": "Keep learning! 🌟"}

def get_grade(percentage):
    if percentage >= 90: return 'A+'; 
    elif percentage >= 80: return 'A'; 
    elif percentage >= 70: return 'B'; 
    elif percentage >= 60: return 'C'; 
    elif percentage >= 50: return 'D'; 
    else: return 'F'

# --- Admin Authentication Routes ---
@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    if 'user_id' in session:
        user = User.query.get(session['user_id'])
        if user and user.is_admin:
            return redirect(url_for('admin_dashboard'))
        else:
            return redirect(url_for('index'))
    
    if request.method == 'POST':
        data = request.get_json()
        
        # Validate input data
        if not data or not data.get('email') or not data.get('password'):
            return jsonify({'success': False, 'message': 'Email and password are required'}), 400
        
        user = User.query.filter_by(email=data['email']).first()

        # FIX: Check each condition separately for better validation
        if not user:
            return jsonify({'success': False, 'message': 'Invalid admin credentials or insufficient privileges'}), 401
        
        if not user.is_admin:
            return jsonify({'success': False, 'message': 'Invalid admin credentials or insufficient privileges'}), 401
        
        if not check_password_hash(user.password, data['password']):
            return jsonify({'success': False, 'message': 'Invalid admin credentials or insufficient privileges'}), 401
        
        # Login successful
        session['user_id'] = user.id
        session['username'] = user.username
        session['is_admin'] = user.is_admin
        return jsonify({'success': True, 'message': 'Admin login successful'})

    return render_template('admin-login.html')

@app.route('/admin/register', methods=['GET', 'POST'])
def admin_register():
    if 'user_id' in session:
        user = User.query.get(session['user_id'])
        if user and user.is_admin:
            return redirect(url_for('admin_dashboard'))
        else:
            return redirect(url_for('index'))
    
    if request.method == 'POST':
        data = request.get_json()
        
        # Check admin access code (set ADMIN_ACCESS_CODE in .env file for security)
        admin_access_code = os.getenv('ADMIN_ACCESS_CODE', 'admin2025')
        print(f"[ADMIN] Admin registration attempt with code: {data.get('admin_code', 'NOT_PROVIDED')}")
        if data.get('admin_code') != admin_access_code:
            return jsonify({'success': False, 'message': 'Invalid admin access code'}), 400

        if User.query.filter_by(email=data['email']).first():
            return jsonify({'success': False, 'message': 'Email already exists'}), 400

        if User.query.filter_by(username=data['username']).first():
            return jsonify({'success': False, 'message': 'Username already exists'}), 400

        hashed_password = generate_password_hash(data['password'])
        
        new_user = User(
            username=data['username'],
            email=data['email'],
            password=hashed_password,
            is_admin=True  # Grant admin privileges
        )

        db.session.add(new_user)
        db.session.flush()  # Get user ID before commit
        user_id = new_user.id
        
        # Create default profile
        new_profile = Profile(user_id=user_id, preferred_difficulty='medium')
        db.session.add(new_profile)
        
        db.session.commit()

        # Automatically log in the admin after successful registration
        session.clear()  # Clear any existing session data
        session['user_id'] = user_id
        session['username'] = new_user.username
        session['is_admin'] = True
        session.permanent = True
        debug_log(f"Admin automatically logged in. Session set: {dict(session)}")
        
        # Return redirect URL for admin dashboard
        redirect_url = url_for('admin_dashboard')
        
        return jsonify({
            'success': True, 
            'message': 'Admin registration successful',
            'user_id': user_id,
            'username': new_user.username,
            'is_admin': True,
            'redirect_url': redirect_url
        })

    return render_template('admin-register.html')

# --- [MODULE 6] Admin & Feedback Routes ---
@app.route('/api/submit-feedback', methods=['POST'])
@login_required
def submit_feedback():
    data = request.get_json()
    question_text = data.get('question_text')
    feedback_text = data.get('feedback_text')
    is_flagged = data.get('is_flagged', False)
    answer_id = data.get('answer_id')  # New: optionally link to QuizAnswer
    if not question_text or not feedback_text or not feedback_text.strip():
        return jsonify({'success': False, 'message': 'Missing question or feedback text.'}), 400
    try:
        feedback = QuestionFeedback(
            user_id=session['user_id'],
            question_text=str(question_text)[:10000],
            feedback_text=str(feedback_text).strip()[:2000],
            is_flagged=bool(is_flagged),
            answer_id=answer_id if answer_id else None
        )
        db.session.add(feedback)
        db.session.commit()
        print(f"[v1][INFO] Feedback submitted by user {session['user_id']}, linked to answer {answer_id}")
        return jsonify({'success': True, 'message': 'Feedback submitted successfully. Thank you!'})
    except Exception as e:
        print(f"[v1][ERROR] Error saving feedback: {e}")
        db.session.rollback()
        return jsonify({'success': False, 'message': 'Could not save feedback due to a server error.'}), 500

@app.route('/admin')
@admin_required
def admin_dashboard():
    try:
        # Feedback data - Only show flagged questions (eager load user and answer relationships)
        feedback_items = QuestionFeedback.query.options(
            joinedload(QuestionFeedback.user),
            joinedload(QuestionFeedback.answer)
        ).filter_by(is_flagged=True, is_resolved=False).order_by(QuestionFeedback.created_at.desc()).limit(100).all()
        flagged_count = QuestionFeedback.query.filter_by(is_flagged=True, is_resolved=False).count()
        
        # User statistics
        user_count = User.query.count()
        active_users = User.query.filter(User.created_at >= datetime.now() - timedelta(days=30)).count()
        recent_users = User.query.order_by(User.created_at.desc()).limit(5).all()
        
        # Quiz statistics
        quiz_count = QuizAttempt.query.count()
        total_quizzes = quiz_count
        avg_score = db.session.query(db.func.avg(QuizAttempt.score)).scalar() or 0
        avg_score = round(avg_score, 1)
        
        # Content statistics
        material_count = LearningMaterial.query.count()
        question_count = QuestionFeedback.query.count()  # Approximate question count
        recent_materials = LearningMaterial.query.order_by(LearningMaterial.created_at.desc()).limit(5).all()
        
        # Contest data for Contest Admin tab
        contests = Contest.query.order_by(Contest.created_at.desc()).all()
        materials = LearningMaterial.query.order_by(LearningMaterial.created_at.desc()).all()
        now = datetime.utcnow()
        
        # Analytics data
        popular_subject = "General"  # Placeholder - could be calculated from actual data
        avg_duration = 15  # Placeholder - could be calculated from quiz attempts
        uptime = 99.9  # Placeholder - could be calculated from system logs
        
        # Helper function to get topic for feedback item
        def get_topic_for_feedback(answer_id):
            if answer_id:
                answer = QuizAnswer.query.get(answer_id)
                if answer and answer.attempt_id:
                    attempt = QuizAttempt.query.get(answer.attempt_id)
                    if attempt:
                        return attempt.topic
            return None
        
        return render_template('admin.html', 
            feedback_items=feedback_items,
            flagged_count=flagged_count,
            user_count=user_count,
            active_users=active_users,
            recent_users=recent_users,
            quiz_count=quiz_count,
            total_quizzes=total_quizzes,
            avg_score=avg_score,
            material_count=material_count,
            question_count=question_count,
            recent_materials=recent_materials,
            popular_subject=popular_subject,
            avg_duration=avg_duration,
            uptime=uptime,
            get_topic_for_feedback=get_topic_for_feedback,
            contests=contests,
            materials=materials,
            now=now
        )
    except Exception as e: 
        print(f"[ADMIN][ERROR] Error loading admin dashboard: {e}")
        flash("Could not load admin data.", "danger")
        return redirect(url_for('index'))

@app.route('/admin/resolve-feedback/<int:feedback_id>', methods=['POST'])
@admin_required
def resolve_feedback(feedback_id):
    try:
        feedback = QuestionFeedback.query.get(feedback_id)
        if feedback: 
            feedback.is_resolved = True
            db.session.commit()
            return jsonify({'success': True, 'message': f'Feedback ID {feedback_id} marked as resolved.'})
        else: 
            return jsonify({'success': False, 'message': 'Feedback item not found.'}), 404
    except Exception as e: 
        print(f"[ADMIN][ERROR] Error resolving feedback: {e}")
        return jsonify({'success': False, 'message': 'Error resolving feedback.'}), 500

@app.route('/admin/resolve-all-feedback', methods=['POST'])
@admin_required
def resolve_all_feedback():
    try:
        feedback_items = QuestionFeedback.query.filter_by(is_resolved=False).all()
        for feedback in feedback_items:
            feedback.is_resolved = True
        db.session.commit()
        return jsonify({'success': True, 'message': f'All {len(feedback_items)} feedback items marked as resolved.'})
    except Exception as e: 
        print(f"[ADMIN][ERROR] Error resolving all feedback: {e}")
        return jsonify({'success': False, 'message': 'Error resolving all feedback.'}), 500

@app.route('/admin/feedback-details/<int:feedback_id>')
@admin_required
def feedback_details(feedback_id):
    try:
        feedback = QuestionFeedback.query.get(feedback_id)
        if not feedback:
            return jsonify({'error': 'Feedback not found'}), 404
        # Default response
        response = {
                'question_text': feedback.question_text,
                'feedback_text': feedback.feedback_text,
                'user_id': feedback.user_id,
                'created_at': feedback.created_at.strftime('%Y-%m-%d %H:%M'),
            'is_flagged': feedback.is_flagged,
            'answer_id': feedback.answer_id
        }
        # If feedback is linked to a QuizAnswer, include more info
        if feedback.answer_id:
            answer = QuizAnswer.query.get(feedback.answer_id)
            if answer:
                response['user_answer'] = answer.user_answer_json
                response['explanation'] = answer.explanation
                response['question_type'] = answer.question_type
                response['attempt_id'] = answer.attempt_id
                # Try to look up topic from parent attempt
                attempt = QuizAttempt.query.get(answer.attempt_id) if answer.attempt_id else None
                response['topic'] = attempt.topic if attempt else None
        return jsonify(response)
    except Exception as e: 
        print(f"[ADMIN][ERROR] Error getting feedback details: {e}")
        return jsonify({'error': 'Error retrieving feedback details'}), 500

@app.route('/admin/material-details/<int:material_id>')
@admin_required
def material_details(material_id):
    try:
        material = LearningMaterial.query.get(material_id)
        if material:
            return jsonify({
                'success': True,
                'material': {
                    'id': material.id,
                    'title': material.title,
                    'content': material.content,
                    'material_type': material.material_type,
                    'created_at': material.created_at.strftime('%Y-%m-%d %H:%M'),
                    'user_id': material.user_id
                }
            })
        else:
            return jsonify({'success': False, 'message': 'Material not found.'}), 404
    except Exception as e: 
        print(f"[ADMIN][ERROR] Error getting material details: {e}")
        return jsonify({'success': False, 'message': 'Error retrieving material details.'}), 500

@app.route('/admin/update-material/<int:material_id>', methods=['PUT'])
@admin_required
def update_material(material_id):
    try:
        material = LearningMaterial.query.get(material_id)
        if not material:
            return jsonify({'success': False, 'message': 'Material not found.'}), 404
        
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'message': 'No data provided.'}), 400
        
        # Update material fields
        material.title = data.get('title', material.title)
        material.content = data.get('content', material.content)
        material.material_type = data.get('material_type', material.material_type)
        
        db.session.commit()
        return jsonify({'success': True, 'message': 'Material updated successfully.'})
    except Exception as e: 
        print(f"[ADMIN][ERROR] Error updating material: {e}")
        db.session.rollback()
        return jsonify({'success': False, 'message': 'Error updating material.'}), 500

@app.route('/admin/delete-material/<int:material_id>', methods=['DELETE'])
@admin_required
def delete_material(material_id):
    try:
        material = LearningMaterial.query.get(material_id)
        if material:
            db.session.delete(material)
            db.session.commit()
            return jsonify({'success': True, 'message': 'Material deleted successfully.'})
        else:
            return jsonify({'success': False, 'message': 'Material not found.'}), 404
    except Exception as e: 
        print(f"[ADMIN][ERROR] Error deleting material: {e}")
        return jsonify({'success': False, 'message': 'Error deleting material.'}), 500

@app.route('/admin/export-users')
@admin_required
def export_users():
    """Export all users to CSV"""
    try:
        users = User.query.all()
        
        # Create CSV content
        import io
        import csv
        output = io.StringIO()
        writer = csv.writer(output)
        
        # Write header
        writer.writerow(['ID', 'Username', 'Email', 'Created At', 'Is Admin', 'Total Quizzes'])
        
        # Write user data
        for user in users:
            quiz_count = QuizAttempt.query.filter_by(user_id=user.id).count()
            writer.writerow([
                user.id,
                user.username,
                user.email,
                user.created_at.strftime('%Y-%m-%d %H:%M'),
                'Yes' if user.is_admin else 'No',
                quiz_count
            ])
        
        # Prepare response
        output.seek(0)
        from flask import make_response
        response = make_response(output.getvalue())
        response.headers['Content-Disposition'] = 'attachment; filename=users_export.csv'
        response.headers['Content-Type'] = 'text/csv'
        
        print(f"[ADMIN] Exported {len(users)} users to CSV")
        return response
    except Exception as e: 
        print(f"[ADMIN][ERROR] Error exporting users: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'message': f'Error exporting users: {str(e)}'}), 500

@app.route('/admin/export-analytics')
@admin_required
def export_analytics():
    """Export quiz attempts and analytics to CSV"""
    try:
        attempts = QuizAttempt.query.order_by(QuizAttempt.completed_at.desc()).all()
        
        # Create CSV content
        import io
        import csv
        output = io.StringIO()
        writer = csv.writer(output)
        
        # Write header
        writer.writerow(['Attempt ID', 'User', 'Topic', 'Score', 'Total Questions', 'Percentage', 'Completed At'])
        
        # Write attempt data
        for attempt in attempts:
            user = User.query.get(attempt.user_id)
            percentage = (attempt.score / attempt.total_questions * 100) if attempt.total_questions > 0 else 0
            writer.writerow([
                attempt.id,
                user.username if user else 'Unknown',
                attempt.topic,
                attempt.score,
                attempt.total_questions,
                f"{percentage:.1f}%",
                attempt.completed_at.strftime('%Y-%m-%d %H:%M')
            ])
        
        # Prepare response
        output.seek(0)
        from flask import make_response
        response = make_response(output.getvalue())
        response.headers['Content-Disposition'] = 'attachment; filename=quiz_analytics.csv'
        response.headers['Content-Type'] = 'text/csv'
        
        print(f"[ADMIN] Exported {len(attempts)} quiz attempts to CSV")
        return response
    except Exception as e: 
        print(f"[ADMIN][ERROR] Error exporting analytics: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'message': f'Error exporting analytics: {str(e)}'}), 500

# --- Enhanced Feedback Management Routes ---
@app.route('/admin/feedback-list')
@admin_required
def feedback_list():
    try:
        feedback_items = QuestionFeedback.query.filter_by(is_resolved=False).order_by(QuestionFeedback.created_at.desc()).all()
        feedback_data = []
        for item in feedback_items:
            feedback_data.append({
                'id': item.id,
                'user_id': item.user_id,
                'question_text': item.question_text,
                'feedback_text': item.feedback_text,
                'is_flagged': item.is_flagged,
                'created_at': item.created_at.strftime('%Y-%m-%d %H:%M')
            })
        return jsonify({'success': True, 'feedback_items': feedback_data})
    except Exception as e:
        print(f"[ADMIN][ERROR] Error fetching feedback list: {e}")
        return jsonify({'success': False, 'message': 'Error fetching feedback list.'}), 500

@app.route('/admin/flag-feedback/<int:feedback_id>', methods=['POST'])
@admin_required
def flag_feedback(feedback_id):
    try:
        feedback = QuestionFeedback.query.get(feedback_id)
        if feedback:
            feedback.is_flagged = True
            db.session.commit()
            return jsonify({'success': True, 'message': 'Feedback flagged successfully.'})
        else:
            return jsonify({'success': False, 'message': 'Feedback not found.'}), 404
    except Exception as e:
        print(f"[ADMIN][ERROR] Error flagging feedback: {e}")
        return jsonify({'success': False, 'message': 'Error flagging feedback.'}), 500

@app.route('/admin/unflag-feedback/<int:feedback_id>', methods=['POST'])
@admin_required
def unflag_feedback(feedback_id):
    try:
        feedback = QuestionFeedback.query.get(feedback_id)
        if feedback:
            feedback.is_flagged = False
            db.session.commit()
            return jsonify({'success': True, 'message': 'Flag removed successfully.'})
        else:
            return jsonify({'success': False, 'message': 'Feedback not found.'}), 404
    except Exception as e:
        print(f"[ADMIN][ERROR] Error removing flag: {e}")
        return jsonify({'success': False, 'message': 'Error removing flag.'}), 500

# Test route to create sample flagged feedback
@app.route('/admin/create-test-flagged-feedback', methods=['POST'])
@admin_required
def create_test_flagged_feedback():
    try:
        # Create some test flagged feedback
        test_feedback = [
            QuestionFeedback(
                user_id=1,
                question_text="This is a test flagged question with inappropriate content",
                feedback_text="This question contains offensive language and should be removed immediately.",
                is_flagged=True,
                is_resolved=False,
                created_at=datetime.now()
            ),
            QuestionFeedback(
                user_id=2,
                question_text="Another flagged question with spam content",
                feedback_text="This appears to be spam and should be flagged for review.",
                is_flagged=True,
                is_resolved=False,
                created_at=datetime.now() - timedelta(hours=2)
            ),
            QuestionFeedback(
                user_id=3,
                question_text="Normal question without issues",
                feedback_text="This is regular feedback that should not be flagged.",
                is_flagged=False,
                is_resolved=False,
                created_at=datetime.now() - timedelta(hours=1)
            )
        ]
        
        for feedback in test_feedback:
            db.session.add(feedback)
        
        db.session.commit()
        return jsonify({'success': True, 'message': 'Test flagged feedback created successfully.'})
    except Exception as e:
        print(f"[ADMIN][ERROR] Error creating test feedback: {e}")
        return jsonify({'success': False, 'message': 'Error creating test feedback.'}), 500

# Debug route to check feedback status
@app.route('/admin/debug-feedback')
@admin_required
def debug_feedback():
    try:
        all_feedback = QuestionFeedback.query.all()
        flagged_feedback = QuestionFeedback.query.filter_by(is_flagged=True).all()
        unresolved_feedback = QuestionFeedback.query.filter_by(is_resolved=False).all()
        
        debug_info = {
            'total_feedback': len(all_feedback),
            'flagged_feedback': len(flagged_feedback),
            'unresolved_feedback': len(unresolved_feedback),
            'flagged_items': [
                {
                    'id': item.id,
                    'user_id': item.user_id,
                    'question_text': item.question_text[:50] + '...',
                    'feedback_text': item.feedback_text[:50] + '...',
                    'is_flagged': item.is_flagged,
                    'is_resolved': item.is_resolved,
                    'created_at': item.created_at.strftime('%Y-%m-%d %H:%M')
                }
                for item in flagged_feedback
            ]
        }
        
        return jsonify({'success': True, 'debug_info': debug_info})
    except Exception as e:
        print(f"[ADMIN][ERROR] Error in debug feedback: {e}")
        return jsonify({'success': False, 'message': 'Error in debug feedback.'}), 500

# --- User Management Routes ---
@app.route('/admin/user-details/<int:user_id>')
@admin_required
def user_details(user_id):
    try:
        user = User.query.get(user_id)
        if user:
            # Get user statistics
            total_quizzes = QuizAttempt.query.filter_by(user_id=user_id).count()
            total_materials = LearningMaterial.query.filter_by(user_id=user_id).count()
            total_feedback = QuestionFeedback.query.filter_by(user_id=user_id).count()
            
            # Calculate average score
            avg_score = 0
            if total_quizzes > 0:
                quiz_scores = db.session.query(QuizAttempt.score, QuizAttempt.total_questions).filter_by(user_id=user_id).all()
                if quiz_scores:
                    total_percentage = sum((score / total) * 100 for score, total in quiz_scores if total > 0)
                    avg_score = round(total_percentage / len(quiz_scores), 1)
            
            return jsonify({
                'success': True,
                'user': {
                    'id': user.id,
                    'username': user.username,
                    'email': user.email,
                    'is_admin': user.is_admin,
                    'created_at': user.created_at.strftime('%Y-%m-%d %H:%M'),
                    'total_quizzes': total_quizzes,
                    'total_materials': total_materials,
                    'total_feedback': total_feedback,
                    'avg_score': avg_score
                }
            })
        else:
            return jsonify({'success': False, 'message': 'User not found.'}), 404
    except Exception as e: 
        print(f"[ADMIN][ERROR] Error getting user details: {e}")
        return jsonify({'success': False, 'message': 'Error retrieving user details.'}), 500
@app.route('/admin/update-user/<int:user_id>', methods=['PUT'])
@admin_required
def update_user(user_id):
    try:
        user = User.query.get(user_id)
        if not user:
            return jsonify({'success': False, 'message': 'User not found.'}), 404
        
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'message': 'No data provided.'}), 400
        
        # Validate required fields are present
        if 'username' not in data or 'email' not in data:
            return jsonify({'success': False, 'message': 'Username and email are required.'}), 400
        
        # Validate required fields
        if 'username' in data:
            username = data['username'].strip() if isinstance(data['username'], str) else ''
            if not username:
                return jsonify({'success': False, 'message': 'Username cannot be empty.'}), 400
            if len(username) > 80:
                return jsonify({'success': False, 'message': 'Username must be 80 characters or less.'}), 400
            if username != user.username:
                existing_user = User.query.filter(User.username == username, User.id != user_id).first()
            if existing_user:
                return jsonify({'success': False, 'message': 'Username already exists.'}), 400
                user.username = username
        
        if 'email' in data:
            email = data['email'].strip() if isinstance(data['email'], str) else ''
            if not email:
                return jsonify({'success': False, 'message': 'Email cannot be empty.'}), 400
            if len(email) > 120:
                return jsonify({'success': False, 'message': 'Email must be 120 characters or less.'}), 400
            # Basic email validation
            if '@' not in email:
                return jsonify({'success': False, 'message': 'Invalid email format.'}), 400
            email_parts = email.split('@')
            if len(email_parts) != 2 or not email_parts[0] or not email_parts[1]:
                return jsonify({'success': False, 'message': 'Invalid email format.'}), 400
            if '.' not in email_parts[1]:
                return jsonify({'success': False, 'message': 'Invalid email format.'}), 400
            if email != user.email:
                existing_user = User.query.filter(User.email == email, User.id != user_id).first()
            if existing_user:
                return jsonify({'success': False, 'message': 'Email already exists.'}), 400
                user.email = email
        
        # Update admin status
        if 'is_admin' in data:
            user.is_admin = bool(data['is_admin'])
        
        # Update password only if provided and not empty
        if 'password' in data:
            password = data['password']
            if password and isinstance(password, str) and password.strip():
                password = password.strip()
                if len(password) < 6:
                    return jsonify({'success': False, 'message': 'Password must be at least 6 characters long.'}), 400
                user.password = generate_password_hash(password)
        
        db.session.commit()
        return jsonify({'success': True, 'message': 'User updated successfully.'})
    except ValueError as e:
        print(f"[ADMIN][ERROR] Validation error updating user: {e}")
        db.session.rollback()
        return jsonify({'success': False, 'message': f'Validation error: {str(e)}'}), 400
    except Exception as e: 
        print(f"[ADMIN][ERROR] Error updating user: {e}")
        import traceback
        traceback.print_exc()
        db.session.rollback()
        return jsonify({'success': False, 'message': f'Error updating user: {str(e)}'}), 500

@app.route('/admin/users')
@admin_required
def admin_users():
    """Get all users with their details for admin panel"""
    try:
        users = User.query.order_by(User.created_at.desc()).all()
        users_data = []
        
        for user in users:
            # Get quiz statistics for each user
            quiz_count = QuizAttempt.query.filter_by(user_id=user.id).count()
            total_score = db.session.query(db.func.sum(QuizAttempt.score)).filter_by(user_id=user.id).scalar() or 0
            avg_score = 0
            if quiz_count > 0:
                quiz_scores = db.session.query(QuizAttempt.score, QuizAttempt.total_questions).filter_by(user_id=user.id).all()
                if quiz_scores:
                    total_percentage = sum((score / total) * 100 for score, total in quiz_scores if total > 0)
                    avg_score = round(total_percentage / len(quiz_scores), 1)
            
            users_data.append({
                'id': user.id,
                'username': user.username,
                'email': user.email,
                'is_admin': user.is_admin,
                'created_at': user.created_at.strftime('%Y-%m-%d %H:%M'),
                'quiz_count': quiz_count,
                'avg_score': avg_score,
                'password_hash': user.password[:30] + '...' if user.password else None  # First 30 chars for verification
            })
        
        return jsonify({
            'success': True,
            'users': users_data,
            'total': len(users_data)
        })
    except Exception as e:
        print(f"[ADMIN][ERROR] Error getting users: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'message': f'Error retrieving users: {str(e)}'}), 500

@app.route('/admin/user-statistics')
@admin_required
def user_statistics():
    try:
        # Overall statistics
        total_users = User.query.count()
        admin_users = User.query.filter_by(is_admin=True).count()
        total_quizzes = QuizAttempt.query.count()
        
        # Calculate average score across all users
        avg_score = 0
        if total_quizzes > 0:
            quiz_scores = db.session.query(QuizAttempt.score, QuizAttempt.total_questions).all()
            if quiz_scores:
                total_percentage = sum((score / total) * 100 for score, total in quiz_scores if total > 0)
                avg_score = round(total_percentage / len(quiz_scores), 1)
        
        # Recent users
        recent_users = User.query.order_by(User.created_at.desc()).limit(10).all()
        recent_users_data = [{
            'username': user.username,
            'created_at': user.created_at.strftime('%Y-%m-%d %H:%M')
        } for user in recent_users]
        
        return jsonify({
            'success': True,
            'stats': {
                'total_users': total_users,
                'admin_users': admin_users,
                'total_quizzes': total_quizzes,
                'avg_score': avg_score,
                'recent_users': recent_users_data
            }
        })
    except Exception as e: 
        print(f"[ADMIN][ERROR] Error getting user statistics: {e}")
        return jsonify({'success': False, 'message': 'Error retrieving user statistics.'}), 500

@app.route('/admin/user-statistics/<int:user_id>')
@admin_required
def user_statistics_single(user_id):
    try:
        user = User.query.get(user_id)
        if not user:
            return jsonify({'success': False, 'message': 'User not found.'}), 404
        
        # Get user-specific statistics
        total_quizzes = QuizAttempt.query.filter_by(user_id=user_id).count()
        total_materials = LearningMaterial.query.filter_by(user_id=user_id).count()
        total_feedback = QuestionFeedback.query.filter_by(user_id=user_id).count()
        
        # Calculate average score
        avg_score = 0
        if total_quizzes > 0:
            quiz_scores = db.session.query(QuizAttempt.score, QuizAttempt.total_questions).filter_by(user_id=user_id).all()
            if quiz_scores:
                total_percentage = sum((score / total) * 100 for score, total in quiz_scores if total > 0)
                avg_score = round(total_percentage / len(quiz_scores), 1)
        
        return jsonify({
            'success': True,
            'stats': {
                'total_quizzes': total_quizzes,
                'total_materials': total_materials,
                'total_feedback': total_feedback,
                'avg_score': avg_score
            }
        })
    except Exception as e: 
        print(f"[ADMIN][ERROR] Error getting user statistics: {e}")
        return jsonify({'success': False, 'message': 'Error retrieving user statistics.'}), 500

@app.route('/admin/export-user-statistics')
@admin_required
def export_user_statistics():
    """Export detailed user statistics to CSV"""
    try:
        users = User.query.all()
        
        # Create CSV content
        import io
        import csv
        output = io.StringIO()
        writer = csv.writer(output)
        
        # Write header
        writer.writerow(['User ID', 'Username', 'Email', 'Is Admin', 'Quiz Attempts', 'Avg Score %', 'Total Materials', 'Joined Date'])
        
        # Write user statistics
        for user in users:
            # Get quiz attempts
            attempts = QuizAttempt.query.filter_by(user_id=user.id).all()
            num_attempts = len(attempts)
        
            # Calculate average score
            if attempts:
                percentages = [(a.score / a.total_questions * 100) if a.total_questions > 0 else 0 for a in attempts]
                avg_score = round(sum(percentages) / len(percentages), 1) if percentages else 0
            else:
                avg_score = 0
            
            # Get materials count
            materials_count = LearningMaterial.query.filter_by(user_id=user.id).count()
            
            writer.writerow([
                user.id,
                user.username,
                user.email,
                'Yes' if user.is_admin else 'No',
                num_attempts,
                f"{avg_score}%",
                materials_count,
                user.created_at.strftime('%Y-%m-%d')
            ])
        
        # Prepare response
        output.seek(0)
        from flask import make_response
        response = make_response(output.getvalue())
        response.headers['Content-Disposition'] = 'attachment; filename=user_statistics.csv'
        response.headers['Content-Type'] = 'text/csv'
        
        print(f"[ADMIN] Exported statistics for {len(users)} users to CSV")
        return response
    except Exception as e: 
        print(f"[ADMIN][ERROR] Error exporting user statistics: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'message': f'Error exporting user statistics: {str(e)}'}), 500

# --- Demo Route ---
@app.route('/api/demo-evaluate')
def demo_evaluate():
    """Useful non-auth route for testing evaluation logic."""
    examples = []
    q1 = {'question': 'Cap France?', 'question_type': 'mcq_single', 'options': ['Berlin', 'Paris', 'Rome', 'Madrid'], 'correct_answer': 1, 'explanation': '...'}
    examples.append({'case': 'MCQ1 OK', 'q': q1, 'ans': 1}); examples.append({'case': 'MCQ1 WRONG', 'q': q1, 'ans': 0})
    q2 = {'question': 'Primes?', 'question_type': 'mcq_multiple', 'options': ['4', '5', '6', '7'], 'correct_answer': [1, 3], 'explanation': '...'}
    examples.append({'case': 'MCQM OK', 'q': q2, 'ans': [1, 3]}); examples.append({'case': 'MCQM PART', 'q': q2, 'ans': [1]}); examples.append({'case': 'MCQM WRONG', 'q': q2, 'ans': [0, 2]})
    q3 = {'question': 'Flat earth?', 'question_type': 'true_false', 'correct_answer': False, 'explanation': '...'}
    examples.append({'case': 'TF OK', 'q': q3, 'ans': 'false'}); examples.append({'case': 'TF WRONG', 'q': q3, 'ans': True})
    q4 = {'question': 'Plant food?', 'question_type': 'short_answer', 'correct_answer': 'Photosynthesis', 'explanation': '...'}
    examples.append({'case': 'SA OK', 'q': q4, 'ans': 'Photosynthesis'}); examples.append({'case': 'SA VAR', 'q': q4, 'ans': ' photosynthesis. '}); examples.append({'case': 'SA WRONG', 'q': q4, 'ans': 'Respiration'})
    results = []
    for ex in examples: ev = evaluate_answer(ex['q'], ex['ans']); fb = generate_feedback(ex['q'], ev); results.append({'case': ex['case'], 'eval': ev, 'fb': fb})
    return jsonify({'success': True, 'demo_results': results})


@app.route('/contact')
def contact():
    """Contact page with full contact information"""
    return render_template('contact.html')

@app.route('/admin/assign-extra/<int:answer_id>', methods=['POST'])
@admin_required
def assign_extra(answer_id):
    try:
        print(f"[ADMIN] Attempting to assign extra credit to answer ID {answer_id}")
        
        if not answer_id or answer_id <= 0:
            print(f"[ADMIN][ERROR] Invalid answer_id: {answer_id}")
            return jsonify({'success': False, 'message': 'Invalid answer ID provided.'}), 400
        
        answer = QuizAnswer.query.get(answer_id)
        if answer:
            if answer.extra_credit:
                print(f"[ADMIN][INFO] Answer ID {answer_id} already has extra credit assigned")
                return jsonify({'success': False, 'message': 'Extra credit has already been assigned to this answer.'}), 400
            
            answer.extra_credit = True
            db.session.commit()
            print(f"[ADMIN] Successfully assigned extra credit to answer ID {answer_id}")
            
            # Also update the attempt score if needed (optional - for immediate score update)
            attempt = QuizAttempt.query.get(answer.attempt_id)
            if attempt:
                print(f"[ADMIN] Answer belongs to attempt ID {attempt.id}")
            
            return jsonify({
                'success': True, 
                'message': 'Extra credit assigned successfully!',
                'answer_id': answer_id
            })
        else:
            print(f"[ADMIN][ERROR] Quiz answer with ID {answer_id} not found")
            return jsonify({'success': False, 'message': f'Quiz answer with ID {answer_id} not found.'}), 404
    except Exception as e:
        import traceback
        print(f"[ADMIN][ERROR] Error assigning extra credit: {e}")
        print(f"[ADMIN][ERROR] Traceback: {traceback.format_exc()}")
        db.session.rollback()
        return jsonify({
            'success': False, 
            'message': f'Could not assign extra credit due to a server error: {str(e)}'
        }), 500

# --- [MODULE 7] Leaderboard Routes ---

@app.route('/leaderboard')
@login_required
def leaderboard():
    """Display the leaderboard page for students with subject-based filtering"""
    try:
        # Get selected subject from query parameter
        selected_subject = request.args.get('subject', 'All')
        
        # Get all available subjects from scheduled quizzes
        all_subjects = db.session.query(ScheduledQuiz.subject).distinct().all()
        available_subjects = sorted([s[0] for s in all_subjects if s[0]]) + ['General']
        available_subjects = list(dict.fromkeys(available_subjects))  # Remove duplicates
        
        # Build leaderboard data
        leaderboard_data = []
        current_user_rank = None
        
        if selected_subject == 'All':
            # Show overall leaderboard
            top_users = db.session.query(
                Leaderboard, User
            ).join(User, Leaderboard.user_id == User.id).order_by(
                Leaderboard.total_score.desc(),
                Leaderboard.last_updated.asc()
            ).limit(100).all()
            
            current_rank = 1
            prev_score = None
            actual_position = 0
            
            for entry, user in top_users:
                actual_position += 1
                if prev_score is not None and entry.total_score < prev_score:
                    current_rank = actual_position
                
                leaderboard_data.append({
                    'rank': current_rank,
                    'user_id': user.id,
                    'username': user.username,
                    'total_score': entry.total_score,
                    'total_quizzes': entry.total_quizzes,
                    'last_updated': entry.last_updated,
                    'is_current_user': user.id == session['user_id']
                })
                prev_score = entry.total_score
                
                # Track current user rank
                if user.id == session['user_id']:
                    current_user_rank = {
                        'rank': current_rank,
                        'total_score': entry.total_score,
                        'total_quizzes': entry.total_quizzes
                    }
            
            # Get current user's rank if not in top 100
            if not current_user_rank:
                user_entry = Leaderboard.query.filter_by(user_id=session['user_id']).first()
                if user_entry:
                    higher_scores = db.session.query(Leaderboard).filter(
                        db.or_(
                            Leaderboard.total_score > user_entry.total_score,
                            db.and_(
                                Leaderboard.total_score == user_entry.total_score,
                                Leaderboard.last_updated < user_entry.last_updated
                            )
                        )
                    ).count()
                    current_user_rank = {
                        'rank': higher_scores + 1,
                        'total_score': user_entry.total_score,
                        'total_quizzes': user_entry.total_quizzes
                    }
        else:
            # Show subject-based leaderboard
            top_users = db.session.query(
                SubjectLeaderboard, User
            ).join(User, SubjectLeaderboard.user_id == User.id).filter(
                SubjectLeaderboard.subject == selected_subject
            ).order_by(
                SubjectLeaderboard.total_score.desc(),
                SubjectLeaderboard.last_updated.asc()
            ).limit(100).all()
            
            current_rank = 1
            prev_score = None
            actual_position = 0
            
            for entry, user in top_users:
                actual_position += 1
                if prev_score is not None and entry.total_score < prev_score:
                    current_rank = actual_position
                
                leaderboard_data.append({
                    'rank': current_rank,
                    'user_id': user.id,
                    'username': user.username,
                    'total_score': entry.total_score,
                    'total_quizzes': entry.total_quizzes,
                    'last_updated': entry.last_updated,
                    'is_current_user': user.id == session['user_id']
                })
                prev_score = entry.total_score
                
                # Track current user rank
                if user.id == session['user_id']:
                    current_user_rank = {
                        'rank': current_rank,
                        'total_score': entry.total_score,
                        'total_quizzes': entry.total_quizzes
                    }
            
            # Get current user's rank in this subject if not in top 100
            if not current_user_rank:
                user_entry = SubjectLeaderboard.query.filter_by(
                    user_id=session['user_id'],
                    subject=selected_subject
                ).first()
                if user_entry:
                    higher_scores = db.session.query(SubjectLeaderboard).filter(
                        SubjectLeaderboard.subject == selected_subject,
                        db.or_(
                            SubjectLeaderboard.total_score > user_entry.total_score,
                            db.and_(
                                SubjectLeaderboard.total_score == user_entry.total_score,
                                SubjectLeaderboard.last_updated < user_entry.last_updated
                            )
                        )
                    ).count()
                    current_user_rank = {
                        'rank': higher_scores + 1,
                        'total_score': user_entry.total_score,
                        'total_quizzes': user_entry.total_quizzes
                    }
        
        # Get published scheduled quizzes for display
        published_quizzes = ScheduledQuiz.query.filter_by(is_published=True).order_by(ScheduledQuiz.start_time).all()
        
        quiz_data = []
        for quiz in published_quizzes:
            status = get_quiz_status(quiz)
            
            # Only show active or upcoming quizzes on leaderboard
            if status in ['active', 'upcoming']:
                # Get user's attempts
                user_attempts = ScheduledQuizAttempt.query.filter_by(
                    quiz_id=quiz.id,
                    user_id=session['user_id'],
                    is_completed=True
                ).count()
                
                can_attempt, attempt_message = can_user_attempt_quiz(quiz, session['user_id'])
                
                # Calculate time remaining
                if status == 'upcoming':
                    time_info = get_time_remaining(quiz.start_time)
                elif status == 'active':
                    time_info = get_time_remaining(quiz.end_time)
                else:
                    time_info = 'Expired'
                
                quiz_data.append({
                    'id': quiz.id,
                    'title': quiz.title,
                    'description': quiz.description,
                    'subject': quiz.subject or 'General',
                    'material_id': quiz.material_id,
                    'start_time': quiz.start_time,
                    'end_time': quiz.end_time,
                    'duration_minutes': quiz.duration_minutes,
                    'max_attempts': quiz.max_attempts,
                    'status': status,
                    'user_attempts': user_attempts,
                    'can_attempt': can_attempt,
                    'attempt_message': attempt_message,
                    'time_info': time_info,
                    'question_count': len(quiz.questions)
                })
        
        return render_template('leaderboard.html', 
                             leaderboard=leaderboard_data,
                             current_user_rank=current_user_rank,
                             published_quizzes=quiz_data,
                             selected_subject=selected_subject,
                             available_subjects=available_subjects)
    except Exception as e:
        print(f"[LEADERBOARD][ERROR] Error loading leaderboard: {e}")
        import traceback
        traceback.print_exc()
        flash('Could not load leaderboard.', 'danger')
        return redirect(url_for('index'))

@app.route('/api/leaderboard')
@login_required
def api_leaderboard():
    """API endpoint to get top 10 leaderboard users"""
    try:
        top_users = db.session.query(
            Leaderboard, User
        ).join(User, Leaderboard.user_id == User.id).order_by(
            Leaderboard.total_score.desc(),
            Leaderboard.last_updated.asc()
        ).limit(10).all()
        
        leaderboard_data = []
        current_rank = 1
        prev_score = None
        actual_position = 0
        
        for entry, user in top_users:
            actual_position += 1
            if prev_score is not None and entry.total_score < prev_score:
                current_rank = actual_position
            
            leaderboard_data.append({
                'rank': current_rank,
                'username': user.username,
                'total_score': entry.total_score,
                'total_quizzes': entry.total_quizzes
            })
            prev_score = entry.total_score
        
        return jsonify({'success': True, 'leaderboard': leaderboard_data})
    except Exception as e:
        print(f"[LEADERBOARD][ERROR] Error fetching leaderboard: {e}")
        return jsonify({'success': False, 'message': 'Could not retrieve leaderboard.'}), 500

@app.route('/api/leaderboard/<int:user_id>')
@login_required
def api_user_rank(user_id):
    """API endpoint to get a specific user's rank and score"""
    try:
        # Check permission: users can only view their own rank unless admin
        if user_id != session['user_id'] and not session.get('is_admin', False):
            return jsonify({'success': False, 'message': 'Permission denied.'}), 403
        
        user_entry = Leaderboard.query.filter_by(user_id=user_id).first()
        if not user_entry:
            return jsonify({'success': False, 'message': 'User not found in leaderboard.'}), 404
        
        # Calculate rank
        higher_scores = db.session.query(Leaderboard).filter(
            db.or_(
                Leaderboard.total_score > user_entry.total_score,
                db.and_(
                    Leaderboard.total_score == user_entry.total_score,
                    Leaderboard.last_updated < user_entry.last_updated
                )
            )
        ).count()
        
        user = User.query.get(user_id)
        
        return jsonify({
            'success': True,
            'rank': higher_scores + 1,
            'username': user.username if user else 'Unknown',
            'total_score': user_entry.total_score,
            'total_quizzes': user_entry.total_quizzes,
            'last_updated': user_entry.last_updated.strftime('%Y-%m-%d %H:%M')
        })
    except Exception as e:
        print(f"[LEADERBOARD][ERROR] Error fetching user rank: {e}")
        return jsonify({'success': False, 'message': 'Could not retrieve user rank.'}), 500

@app.route('/admin/leaderboard-data')
@admin_required
def admin_leaderboard_data():
    """Admin API endpoint to get all leaderboard data"""
    try:
        search_term = request.args.get('search', '').strip()
        
        query = db.session.query(Leaderboard, User).join(User, Leaderboard.user_id == User.id)
        
        # Apply search filter if provided
        if search_term:
            query = query.filter(User.username.ilike(f'%{search_term}%'))
        
        all_users = query.order_by(
            Leaderboard.total_score.desc(),
            Leaderboard.last_updated.asc()
        ).all()
        
        leaderboard_data = []
        current_rank = 1
        prev_score = None
        actual_position = 0
        
        for entry, user in all_users:
            actual_position += 1
            if prev_score is not None and entry.total_score < prev_score:
                current_rank = actual_position
            
            leaderboard_data.append({
                'rank': current_rank,
                'user_id': user.id,
                'username': user.username,
                'email': user.email,
                'total_score': entry.total_score,
                'total_quizzes': entry.total_quizzes,
                'last_updated': entry.last_updated.strftime('%Y-%m-%d %H:%M'),
                'is_admin': user.is_admin
            })
            prev_score = entry.total_score
        
        return jsonify({'success': True, 'leaderboard': leaderboard_data, 'count': len(leaderboard_data)})
    except Exception as e:
        print(f"[ADMIN][ERROR] Error fetching admin leaderboard: {e}")
        return jsonify({'success': False, 'message': 'Could not retrieve leaderboard.'}), 500

@app.route('/admin/reset-leaderboard', methods=['POST'])
@admin_required
def reset_leaderboard():
    """Admin endpoint to reset all leaderboard scores"""
    try:
        # Get confirmation from request
        data = request.get_json() or {}
        if not data.get('confirm', False):
            return jsonify({'success': False, 'message': 'Confirmation required to reset leaderboard.'}), 400
        
        # Delete all leaderboard entries
        deleted_count = Leaderboard.query.delete()
        db.session.commit()
        
        print(f"[ADMIN] Reset leaderboard: {deleted_count} entries deleted")
        return jsonify({
            'success': True,
            'message': f'Leaderboard reset successfully. {deleted_count} entries removed.'
        })
    except Exception as e:
        print(f"[ADMIN][ERROR] Error resetting leaderboard: {e}")
        db.session.rollback()
        return jsonify({'success': False, 'message': 'Could not reset leaderboard.'}), 500

# --- [MODULE 8] Scheduled Quiz Management Routes ---

@app.route('/admin/get-materials')
@admin_required
def get_materials_for_quiz():
    """Get all learning materials for quiz creation"""
    try:
        materials = LearningMaterial.query.order_by(LearningMaterial.created_at.desc()).all()
        
        materials_data = [{
            'id': m.id,
            'title': m.title,
            'material_type': m.material_type,
            'created_at': m.created_at.strftime('%Y-%m-%d')
        } for m in materials]
        
        return jsonify({
            'success': True,
            'materials': materials_data
        })
    except Exception as e:
        print(f"[ADMIN][ERROR] Error loading materials: {e}")
        return jsonify({'success': False, 'message': 'Could not load materials.'}), 500

@app.route('/admin/quizzes')
@admin_required
def admin_quizzes():
    """Get all scheduled quizzes for admin"""
    try:
        quizzes = ScheduledQuiz.query.order_by(ScheduledQuiz.created_at.desc()).all()
        
        quiz_data = []
        for quiz in quizzes:
            try:
                status = get_quiz_status(quiz)
                
                # Get material info if linked
                material_info = None
                if quiz.material_id:
                    material = LearningMaterial.query.get(quiz.material_id)
                    if material:
                        material_info = {
                            'id': material.id,
                            'title': material.title,
                            'material_type': material.material_type
                        }
                
                quiz_data.append({
                    'id': quiz.id,
                    'title': quiz.title,
                    'description': quiz.description or '',
                    'subject': quiz.subject or 'General',
                    'material_id': quiz.material_id,
                    'material': material_info,
                    'start_time': quiz.start_time.strftime('%Y-%m-%d %H:%M') if quiz.start_time else '',
                    'end_time': quiz.end_time.strftime('%Y-%m-%d %H:%M') if quiz.end_time else '',
                    'duration_minutes': quiz.duration_minutes or 30,
                    'max_attempts': quiz.max_attempts or 1,
                    'is_published': quiz.is_published,
                    'status': status,
                    'question_count': len(quiz.questions) if quiz.questions else 0,
                    'attempt_count': len(quiz.attempts) if quiz.attempts else 0,
                    'created_at': quiz.created_at.strftime('%Y-%m-%d %H:%M') if quiz.created_at else ''
                })
            except Exception as quiz_error:
                print(f"[ADMIN][ERROR] Error processing quiz {quiz.id}: {quiz_error}")
                continue
        
        return jsonify({'success': True, 'quizzes': quiz_data})
    except Exception as e:
        print(f"[ADMIN][ERROR] Error fetching quizzes: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'message': f'Could not retrieve quizzes: {str(e)}'}), 500
@app.route('/admin/quiz/create', methods=['POST'])
@admin_required
def create_quiz():
    """Create a new scheduled quiz"""
    try:
        data = request.get_json()
        
        if not data:
            return jsonify({'success': False, 'message': 'No data provided'}), 400
        
        # Validate required fields
        required_fields = ['title', 'start_time', 'end_time']
        for field in required_fields:
            if not data.get(field):
                return jsonify({'success': False, 'message': f'{field} is required'}), 400
        
        # Parse datetimes - handle multiple formats
        try:
            start_str = data['start_time']
            end_str = data['end_time']
            
            # Remove 'Z' and handle timezone
            start_str = start_str.replace('Z', '+00:00') if 'Z' in start_str else start_str
            end_str = end_str.replace('Z', '+00:00') if 'Z' in end_str else end_str
            
            # Try parsing with timezone
            try:
                start_time = datetime.fromisoformat(start_str)
                end_time = datetime.fromisoformat(end_str)
            except:
                # Fallback to basic parsing
                start_time = datetime.strptime(start_str.split('+')[0].split('.')[0], '%Y-%m-%dT%H:%M:%S')
                end_time = datetime.strptime(end_str.split('+')[0].split('.')[0], '%Y-%m-%dT%H:%M:%S')
                
        except Exception as date_error:
            print(f"[ADMIN][ERROR] Date parsing error: {date_error}")
            return jsonify({'success': False, 'message': f'Invalid datetime format: {str(date_error)}'}), 400
        
        # Validate times
        if end_time <= start_time:
            return jsonify({'success': False, 'message': 'End time must be after start time'}), 400
        
        # Note: Authentication and admin check already handled by @admin_required decorator
        # Get user_id from session (set by decorator)
        user_id = session.get('user_id')
        
        # Handle material_id - required for question generation
        material_id = data.get('material_id')
        if not material_id or material_id == '':
            return jsonify({'success': False, 'message': 'Study Material is required to generate questions'}), 400
        
        try:
            material_id = int(material_id)
            material = LearningMaterial.query.get(material_id)
            if not material:
                return jsonify({'success': False, 'message': 'Selected material not found'}), 404
        except (ValueError, TypeError):
            return jsonify({'success': False, 'message': 'Invalid material ID'}), 400
        
        # Get subject/topic
        subject = data.get('subject', 'General').strip()
        if not subject:
            subject = 'General'
        
        # Get question generation parameters
        num_questions = int(data.get('num_questions', 10))
        difficulty = data.get('difficulty', 'medium')
        
        if not (5 <= num_questions <= 30):
            return jsonify({'success': False, 'message': 'Number of questions must be between 5 and 30'}), 400
        
        # Create quiz
        quiz = ScheduledQuiz(
            title=data['title'],
            description=data.get('description', ''),
            subject=subject,
            material_id=material_id,
            created_by=user_id,
            start_time=start_time,
            end_time=end_time,
            duration_minutes=int(data.get('duration_minutes', 30)),
            max_attempts=int(data.get('max_attempts', 1)),
            is_published=False
        )
        
        db.session.add(quiz)
        db.session.flush()  # Get the quiz ID before commit
        quiz_id = quiz.id
        
        # Generate questions automatically
        print(f"[ADMIN] Generating {num_questions} questions for quiz {quiz_id}")
        success, message = generate_scheduled_quiz_questions(quiz_id, material_id, num_questions, difficulty)
        
        if not success:
            db.session.rollback()
            return jsonify({
                'success': False,
                'message': f'Failed to generate questions: {message}'
            }), 500
        
        db.session.commit()
        
        print(f"[ADMIN] Created quiz ID {quiz_id}: {quiz.title} with questions")
        return jsonify({
            'success': True,
            'message': 'Quiz created successfully with questions generated',
            'quiz_id': quiz_id,
            'questions_generated': num_questions
        })
    except Exception as e:
        print(f"[ADMIN][ERROR] Error creating quiz: {e}")
        import traceback
        traceback.print_exc()
        db.session.rollback()
        return jsonify({'success': False, 'message': f'Could not create quiz: {str(e)}'}), 500

@app.route('/admin/quiz/<int:quiz_id>', methods=['GET'])
@admin_required
def get_quiz_details(quiz_id):
    """Get detailed information about a quiz"""
    try:
        quiz = ScheduledQuiz.query.get(quiz_id)
        if not quiz:
            return jsonify({'success': False, 'message': 'Quiz not found'}), 404
        
        status = get_quiz_status(quiz)
        
        questions_data = []
        for q in sorted(quiz.questions, key=lambda x: x.order_index):
            questions_data.append({
                'id': q.id,
                'question_text': q.question_text,
                'question_type': q.question_type,
                'options': json.loads(q.options_json) if q.options_json else None,
                'correct_answer': json.loads(q.correct_answer_json),
                'explanation': q.explanation,
                'difficulty': q.difficulty,
                'points': q.points,
                'order_index': q.order_index
            })
        
        # Get material info if linked
        material_info = None
        if quiz.material_id:
            material = LearningMaterial.query.get(quiz.material_id)
            if material:
                material_info = {
                    'id': material.id,
                    'title': material.title,
                    'material_type': material.material_type
                }
        
        return jsonify({
            'success': True,
            'quiz': {
                'id': quiz.id,
                'title': quiz.title,
                'description': quiz.description,
                'subject': quiz.subject or 'General',
                'material_id': quiz.material_id,
                'material': material_info,
                'start_time': quiz.start_time.strftime('%Y-%m-%dT%H:%M'),
                'end_time': quiz.end_time.strftime('%Y-%m-%dT%H:%M'),
                'duration_minutes': quiz.duration_minutes,
                'max_attempts': quiz.max_attempts,
                'is_published': quiz.is_published,
                'status': status,
                'questions': questions_data
            }
        })
    except Exception as e:
        print(f"[ADMIN][ERROR] Error fetching quiz details: {e}")
        return jsonify({'success': False, 'message': 'Could not retrieve quiz details.'}), 500

@app.route('/admin/quiz/<int:quiz_id>/update', methods=['PUT'])
@admin_required
def update_quiz(quiz_id):
    """Update quiz details"""
    try:
        quiz = ScheduledQuiz.query.get(quiz_id)
        if not quiz:
            return jsonify({'success': False, 'message': 'Quiz not found'}), 404
        
        data = request.get_json()
        
        # Update fields
        if 'title' in data:
            quiz.title = data['title']
        if 'description' in data:
            quiz.description = data['description']
        if 'subject' in data:
            quiz.subject = data['subject'].strip() if data['subject'] else 'General'
        if 'material_id' in data:
            # Handle material_id - convert empty string to None
            material_id = data['material_id']
            if material_id == '' or material_id is None:
                quiz.material_id = None
            else:
                try:
                    quiz.material_id = int(material_id)
                except (ValueError, TypeError):
                    quiz.material_id = None
        if 'start_time' in data:
            quiz.start_time = datetime.fromisoformat(data['start_time'].replace('Z', '+00:00'))
        if 'end_time' in data:
            quiz.end_time = datetime.fromisoformat(data['end_time'].replace('Z', '+00:00'))
        if 'duration_minutes' in data:
            quiz.duration_minutes = data['duration_minutes']
        if 'max_attempts' in data:
            quiz.max_attempts = data['max_attempts']
        
        quiz.updated_at = datetime.utcnow()
        db.session.commit()
        
        print(f"[ADMIN] Updated quiz ID {quiz_id}")
        return jsonify({'success': True, 'message': 'Quiz updated successfully'})
    except Exception as e:
        print(f"[ADMIN][ERROR] Error updating quiz: {e}")
        db.session.rollback()
        return jsonify({'success': False, 'message': 'Could not update quiz.'}), 500

@app.route('/admin/quiz/<int:quiz_id>/publish', methods=['POST'])
@admin_required
def publish_quiz(quiz_id):
    """Publish or unpublish a quiz"""
    try:
        quiz = ScheduledQuiz.query.get(quiz_id)
        if not quiz:
            return jsonify({'success': False, 'message': 'Quiz not found'}), 404
        
        data = request.get_json() or {}
        is_published = data.get('is_published', True)
        
        # Check if quiz has questions
        if is_published and len(quiz.questions) == 0:
            return jsonify({'success': False, 'message': 'Cannot publish quiz without questions'}), 400
        
        quiz.is_published = is_published
        quiz.updated_at = datetime.utcnow()
        db.session.commit()
        
        action = 'published' if is_published else 'unpublished'
        print(f"[ADMIN] Quiz ID {quiz_id} {action}")
        return jsonify({'success': True, 'message': f'Quiz {action} successfully'})
    except Exception as e:
        print(f"[ADMIN][ERROR] Error publishing quiz: {e}")
        db.session.rollback()
        return jsonify({'success': False, 'message': 'Could not publish quiz.'}), 500

@app.route('/admin/quiz/<int:quiz_id>/delete', methods=['DELETE'])
@admin_required
def delete_quiz(quiz_id):
    """Delete a quiz"""
    try:
        quiz = ScheduledQuiz.query.get(quiz_id)
        if not quiz:
            return jsonify({'success': False, 'message': 'Quiz not found'}), 404
        
        db.session.delete(quiz)
        db.session.commit()
        
        print(f"[ADMIN] Deleted quiz ID {quiz_id}")
        return jsonify({'success': True, 'message': 'Quiz deleted successfully'})
    except Exception as e:
        print(f"[ADMIN][ERROR] Error deleting quiz: {e}")
        db.session.rollback()
        return jsonify({'success': False, 'message': 'Could not delete quiz.'}), 500

@app.route('/admin/quiz/<int:quiz_id>/question/add', methods=['POST'])
@admin_required
def add_question_to_quiz(quiz_id):
    """Add a question to a quiz"""
    try:
        quiz = ScheduledQuiz.query.get(quiz_id)
        if not quiz:
            return jsonify({'success': False, 'message': 'Quiz not found'}), 404
        
        data = request.get_json()
        
        # Validate required fields
        required_fields = ['question_text', 'question_type', 'correct_answer']
        for field in required_fields:
            if field not in data:
                return jsonify({'success': False, 'message': f'{field} is required'}), 400
        
        # Calculate points based on difficulty
        difficulty = data.get('difficulty', 'medium')
        points = calculate_difficulty_score(difficulty)
        
        # Get next order index
        max_order = db.session.query(db.func.max(QuizQuestion.order_index)).filter_by(quiz_id=quiz_id).scalar() or -1
        
        question = QuizQuestion(
            quiz_id=quiz_id,
            question_text=data['question_text'],
            question_type=data['question_type'],
            options_json=json.dumps(data.get('options')) if data.get('options') else None,
            correct_answer_json=json.dumps(data['correct_answer']),
            explanation=data.get('explanation', ''),
            difficulty=difficulty,
            points=points,
            order_index=max_order + 1
        )
        
        db.session.add(question)
        db.session.commit()
        
        print(f"[ADMIN] Added question ID {question.id} to quiz ID {quiz_id}")
        return jsonify({
            'success': True,
            'message': 'Question added successfully',
            'question_id': question.id
        })
    except Exception as e:
        print(f"[ADMIN][ERROR] Error adding question: {e}")
        db.session.rollback()
        return jsonify({'success': False, 'message': 'Could not add question.'}), 500

@app.route('/admin/question/<int:question_id>/delete', methods=['DELETE'])
@admin_required
def delete_question(question_id):
    """Delete a question from a quiz"""
    try:
        question = QuizQuestion.query.get(question_id)
        if not question:
            return jsonify({'success': False, 'message': 'Question not found'}), 404
        
        db.session.delete(question)
        db.session.commit()
        
        print(f"[ADMIN] Deleted question ID {question_id}")
        return jsonify({'success': True, 'message': 'Question deleted successfully'})
    except Exception as e:
        print(f"[ADMIN][ERROR] Error deleting question: {e}")
        db.session.rollback()
        return jsonify({'success': False, 'message': 'Could not delete question.'}), 500

# --- Student Scheduled Quiz Routes ---

@app.route('/scheduled-quizzes')
@login_required
def student_scheduled_quizzes():
    """Show available scheduled quizzes to students"""
    try:
        # Get all published quizzes
        quizzes = ScheduledQuiz.query.filter_by(is_published=True).order_by(ScheduledQuiz.start_time).all()
        
        quiz_data = []
        for quiz in quizzes:
            status = get_quiz_status(quiz)
            
            # Get user's attempts
            user_attempts = ScheduledQuizAttempt.query.filter_by(
                quiz_id=quiz.id,
                user_id=session['user_id'],
                is_completed=True
            ).count()
            
            can_attempt, attempt_message = can_user_attempt_quiz(quiz, session['user_id'])
            
            # Calculate time remaining
            if status == 'upcoming':
                time_info = get_time_remaining(quiz.start_time)
            elif status == 'active':
                time_info = get_time_remaining(quiz.end_time)
            else:
                time_info = 'Expired'
            
            quiz_data.append({
                'id': quiz.id,
                'title': quiz.title,
                'description': quiz.description,
                'subject': quiz.subject or 'General',
                'material_id': quiz.material_id,  # Include material_id
                'start_time': quiz.start_time,
                'end_time': quiz.end_time,
                'duration_minutes': quiz.duration_minutes,
                'max_attempts': quiz.max_attempts,
                'status': status,
                'user_attempts': user_attempts,
                'can_attempt': can_attempt,
                'attempt_message': attempt_message,
                'time_info': time_info,
                'question_count': len(quiz.questions)
            })
        
        return render_template('scheduled_quizzes.html',
                             quizzes=quiz_data,
                             username=session.get('username'))
    except Exception as e:
        print(f"[QUIZ][ERROR] Error loading scheduled quizzes: {e}")
        flash('Could not load quizzes.', 'danger')
        return redirect(url_for('index'))

@app.route('/scheduled-quiz/<int:quiz_id>/material')
@login_required
def view_quiz_material(quiz_id):
    """View learning material associated with a quiz (read-only for students)"""
    try:
        quiz = ScheduledQuiz.query.get_or_404(quiz_id)
        
        # Check if quiz is published
        if not quiz.is_published:
            flash('This quiz is not available.', 'danger')
            return redirect(url_for('student_scheduled_quizzes'))
        
        # Get the material
        if not quiz.material_id:
            flash('No learning material is associated with this quiz.', 'info')
            return redirect(url_for('student_scheduled_quizzes'))
        
        material = LearningMaterial.query.get_or_404(quiz.material_id)
        
        return render_template('view_quiz_material.html',
                             quiz=quiz,
                             material=material,
                             is_student=True,
                             username=session.get('username'))
    except Exception as e:
        print(f"[QUIZ][ERROR] Error viewing material: {e}")
        flash('Could not load material.', 'danger')
        return redirect(url_for('student_scheduled_quizzes'))

@app.route('/scheduled-quiz/<int:quiz_id>/start', methods=['GET', 'POST'])
@login_required
def start_scheduled_quiz(quiz_id):
    """Start or resume a scheduled quiz attempt"""
    try:
        quiz = ScheduledQuiz.query.get_or_404(quiz_id)
        
        # FIX: Explicitly check start and end times first
        now = datetime.utcnow()
        
        # Check if quiz is published
        if not quiz.is_published:
            flash('This quiz has not been published yet.', 'warning')
            return redirect(url_for('student_scheduled_quizzes'))
        
        # Check if quiz has started (CRITICAL FIX)
        if now < quiz.start_time:
            time_until_start = get_time_remaining(quiz.start_time)
            flash(f'This quiz has not started yet. It will be available in {time_until_start}.', 'warning')
            return redirect(url_for('student_scheduled_quizzes'))
        
        # Check if quiz has ended
        if now > quiz.end_time:
            flash('This quiz has ended and is no longer available.', 'danger')
            return redirect(url_for('student_scheduled_quizzes'))
        
        # Additional status check
        status = get_quiz_status(quiz)
        if status != 'active':
            flash('This quiz is not currently available.', 'danger')
            return redirect(url_for('student_scheduled_quizzes'))
        
        # Check if user can attempt
        can_attempt, message = can_user_attempt_quiz(quiz, session['user_id'])
        if not can_attempt:
            flash(message, 'warning')
            return redirect(url_for('student_scheduled_quizzes'))
        
        if request.method == 'POST':
            # Handle quiz submission
            return submit_scheduled_quiz(quiz_id)
        
        # Check for incomplete attempt
        attempt = ScheduledQuizAttempt.query.filter_by(
            quiz_id=quiz_id,
            user_id=session['user_id'],
            is_completed=False
        ).first()
        
        if not attempt:
            # Create new attempt
            total_points = sum(q.points for q in quiz.questions)
            attempt = ScheduledQuizAttempt(
                quiz_id=quiz_id,
                user_id=session['user_id'],
                total_points=total_points,
                started_at=datetime.utcnow()
            )
            db.session.add(attempt)
            db.session.commit()
            print(f"[QUIZ] User {session['user_id']} started quiz {quiz_id}, attempt {attempt.id}")
        
        # Get questions sorted by order_index
        questions = sorted(quiz.questions, key=lambda x: x.order_index)
        
        # Get existing answers for this attempt
        existing_answers = {ans.question_id: json.loads(ans.user_answer_json) if ans.user_answer_json else None 
                          for ans in attempt.answers}
        
        # Calculate time remaining
        elapsed_seconds = (datetime.utcnow() - attempt.started_at).total_seconds()
        time_limit_seconds = quiz.duration_minutes * 60
        remaining_seconds = max(0, time_limit_seconds - elapsed_seconds)
        
        return render_template('take_scheduled_quiz.html',
                             quiz=quiz,
                             attempt=attempt,
                             questions=questions,
                             existing_answers=existing_answers,
                             remaining_seconds=int(remaining_seconds),
                             username=session.get('username'))
    except Exception as e:
        print(f"[QUIZ][ERROR] Error starting quiz: {e}")
        flash('Could not start quiz.', 'danger')
        return redirect(url_for('student_scheduled_quizzes'))

def submit_scheduled_quiz(quiz_id):
    """Process quiz submission"""
    try:
        quiz = ScheduledQuiz.query.get_or_404(quiz_id)
        data = request.get_json()
        
        # Get the current attempt
        attempt = ScheduledQuizAttempt.query.filter_by(
            quiz_id=quiz_id,
            user_id=session['user_id'],
            is_completed=False
        ).first()
        
        if not attempt:
            return jsonify({'success': False, 'message': 'No active attempt found'}), 404
        
        # Check if time limit exceeded
        elapsed_seconds = (datetime.utcnow() - attempt.started_at).total_seconds()
        time_limit_seconds = quiz.duration_minutes * 60
        if elapsed_seconds > time_limit_seconds + 30:  # 30 second grace period
            return jsonify({'success': False, 'message': 'Time limit exceeded'}), 400
        
        # Process answers
        answers_data = data.get('answers', {})
        total_score = 0
        
        for question in quiz.questions:
            question_id = str(question.id)
            user_answer = answers_data.get(question_id)
            
            # Parse correct answer
            correct_answer = json.loads(question.correct_answer_json)
            
            # Check if answer is correct
            is_correct = False
            if question.question_type == 'mcq_single':
                is_correct = (user_answer == correct_answer)
            elif question.question_type == 'mcq_multiple':
                is_correct = (set(user_answer or []) == set(correct_answer))
            elif question.question_type == 'true_false':
                is_correct = (str(user_answer).lower() == str(correct_answer).lower())
            elif question.question_type == 'short_answer':
                # Simple string comparison (can be enhanced with fuzzy matching)
                is_correct = (str(user_answer).strip().lower() == str(correct_answer).strip().lower())
            
            points_earned = question.points if is_correct else 0
            total_score += points_earned
            
            # Save or update answer
            existing_answer = ScheduledQuizAnswer.query.filter_by(
                attempt_id=attempt.id,
                question_id=question.id
            ).first()
            
            if existing_answer:
                existing_answer.user_answer_json = json.dumps(user_answer)
                existing_answer.is_correct = is_correct
                existing_answer.points_earned = points_earned
                existing_answer.answered_at = datetime.utcnow()
            else:
                answer = ScheduledQuizAnswer(
                    attempt_id=attempt.id,
                    question_id=question.id,
                    user_answer_json=json.dumps(user_answer),
                    is_correct=is_correct,
                    points_earned=points_earned
                )
                db.session.add(answer)
        
        # Update attempt
        attempt.score = total_score
        attempt.is_completed = True
        attempt.submitted_at = datetime.utcnow()
        attempt.time_taken_seconds = int(elapsed_seconds)
        
        db.session.commit()
        
        # Update general leaderboard
        update_leaderboard(session['user_id'], total_score)
        
        # Update subject-based leaderboard
        subject = quiz.subject or 'General'
        update_subject_leaderboard(session['user_id'], subject, total_score)
        
        print(f"[QUIZ] User {session['user_id']} completed quiz {quiz_id}: {total_score}/{attempt.total_points}")
        
        return jsonify({
            'success': True,
            'message': 'Quiz submitted successfully',
            'score': total_score,
            'total_points': attempt.total_points,
            'attempt_id': attempt.id
        })
    except Exception as e:
        print(f"[QUIZ][ERROR] Error submitting quiz: {e}")
        db.session.rollback()
        return jsonify({'success': False, 'message': 'Could not submit quiz.'}), 500

@app.route('/scheduled-quiz/<int:quiz_id>/results')
@login_required
def view_quiz_results(quiz_id):
    """View results for completed quiz attempts"""
    try:
        quiz = ScheduledQuiz.query.get_or_404(quiz_id)
        
        # Get user's completed attempts
        attempts = ScheduledQuizAttempt.query.filter_by(
            quiz_id=quiz_id,
            user_id=session['user_id'],
            is_completed=True
        ).order_by(ScheduledQuizAttempt.submitted_at.desc()).all()
        
        if not attempts:
            flash('You have not completed this quiz yet.', 'info')
            return redirect(url_for('student_scheduled_quizzes'))
        
        # Prepare attempt data with details
        attempt_details = []
        for attempt in attempts:
            # Calculate percentage
            percentage = (attempt.score / attempt.total_points * 100) if attempt.total_points > 0 else 0
            
            # Get question-wise answers
            answers_dict = {ans.question_id: ans for ans in attempt.answers}
            
            questions_data = []
            for question in sorted(quiz.questions, key=lambda x: x.order_index):
                answer = answers_dict.get(question.id)
                
                # Parse user answer and correct answer
                user_answer = json.loads(answer.user_answer_json) if answer and answer.user_answer_json else None
                correct_answer = json.loads(question.correct_answer_json)
                
                # Format answers for display
                if question.question_type == 'mcq_single':
                    options = json.loads(question.options_json)
                    user_answer_display = options[user_answer] if user_answer is not None and user_answer < len(options) else 'Not answered'
                    correct_answer_display = options[correct_answer] if correct_answer < len(options) else ''
                elif question.question_type == 'mcq_multiple':
                    options = json.loads(question.options_json)
                    user_answer_display = ', '.join([options[i] for i in (user_answer or []) if i < len(options)]) or 'Not answered'
                    correct_answer_display = ', '.join([options[i] for i in correct_answer if i < len(options)])
                else:
                    user_answer_display = str(user_answer) if user_answer is not None else 'Not answered'
                    correct_answer_display = str(correct_answer)
                
                questions_data.append({
                    'question': question,
                    'user_answer': user_answer,
                    'user_answer_display': user_answer_display,
                    'correct_answer_display': correct_answer_display,
                    'is_correct': answer.is_correct if answer else False,
                    'points_earned': answer.points_earned if answer else 0
                })
            
            attempt_details.append({
                'attempt': attempt,
                'percentage': round(percentage, 1),
                'questions_data': questions_data
            })
        
        return render_template('quiz_results.html',
                             quiz=quiz,
                             attempt_details=attempt_details,
                             username=session.get('username'))
    except Exception as e:
        print(f"[QUIZ][ERROR] Error viewing results: {e}")
        flash('Could not load results.', 'danger')
        return redirect(url_for('student_scheduled_quizzes'))

@app.route('/admin/quiz-analytics')
@admin_required
def quiz_analytics():
    """Admin view for quiz analytics and student performance"""
    try:
        # Get all quizzes
        quizzes = ScheduledQuiz.query.order_by(ScheduledQuiz.created_at.desc()).all()
        
        quiz_stats = []
        for quiz in quizzes:
            try:
                # Get all completed attempts
                attempts = ScheduledQuizAttempt.query.filter_by(
                    quiz_id=quiz.id,
                    is_completed=True
                ).all()
                
                if attempts:
                    # Calculate averages safely
                    valid_attempts = [a for a in attempts if a.score is not None and a.total_points is not None]
                    
                    if valid_attempts:
                        avg_score = sum(a.score for a in valid_attempts) / len(valid_attempts)
                        # Calculate percentage for each attempt and average
                        percentages = [(a.score / a.total_points * 100) if a.total_points > 0 else 0 for a in valid_attempts]
                        avg_percentage = sum(percentages) / len(percentages) if percentages else 0
                        
                        # Calculate average time safely
                        time_attempts = [a for a in valid_attempts if a.time_taken_seconds is not None]
                        avg_time = sum(a.time_taken_seconds for a in time_attempts) / len(time_attempts) if time_attempts else 0
                    else:
                        avg_score = 0
                        avg_percentage = 0
                        avg_time = 0
                else:
                    avg_score = 0
                    avg_percentage = 0
                    avg_time = 0
                
                unique_students = len(set(a.user_id for a in attempts)) if attempts else 0
                
                quiz_stats.append({
                    'quiz': quiz,
                    'total_attempts': len(attempts),
                    'unique_students': unique_students,
                    'avg_score': round(avg_score, 1),
                    'avg_percentage': round(avg_percentage, 1),
                    'avg_time_minutes': round(avg_time / 60, 1),
                    'status': get_quiz_status(quiz)
                })
            except Exception as quiz_error:
                print(f"[ADMIN][ERROR] Error processing quiz {quiz.id} analytics: {quiz_error}")
                # Continue with other quizzes even if one fails
                continue
        
        return render_template('admin_quiz_analytics.html',
                             quiz_stats=quiz_stats,
                             username=session.get('username'))
    except Exception as e:
        print(f"[ADMIN][ERROR] Error loading quiz analytics: {e}")
        import traceback
        traceback.print_exc()
        flash(f'Could not load analytics: {str(e)}', 'danger')
        return redirect(url_for('admin_dashboard'))

@app.route('/admin/quiz/<int:quiz_id>/attempts')
@admin_required
def view_quiz_attempts(quiz_id):
    """View all attempts for a specific quiz"""
    try:
        quiz = ScheduledQuiz.query.get_or_404(quiz_id)
        
        # Get all attempts with user info
        attempts = db.session.query(ScheduledQuizAttempt, User).join(
            User, ScheduledQuizAttempt.user_id == User.id
        ).filter(
            ScheduledQuizAttempt.quiz_id == quiz_id,
            ScheduledQuizAttempt.is_completed == True
        ).order_by(ScheduledQuizAttempt.submitted_at.desc()).all()
        
        attempt_data = []
        for attempt, user in attempts:
            percentage = (attempt.score / attempt.total_points * 100) if attempt.total_points > 0 else 0
            
            # Calculate accuracy (percentage of correct answers)
            correct_answers = sum(1 for ans in attempt.answers if ans.is_correct)
            total_questions = len(attempt.answers)
            accuracy = (correct_answers / total_questions * 100) if total_questions > 0 else 0
            
            attempt_data.append({
                'attempt': attempt,
                'user': user,
                'percentage': round(percentage, 1),
                'accuracy': round(accuracy, 1),
                'correct_answers': correct_answers,
                'total_questions': total_questions
            })
        
        return render_template('admin_quiz_attempts.html',
                             quiz=quiz,
                             attempt_data=attempt_data,
                             username=session.get('username'))
    except Exception as e:
        print(f"[ADMIN][ERROR] Error viewing attempts: {e}")
        flash('Could not load attempts.', 'danger')
        return redirect(url_for('quiz_analytics'))
@app.route('/admin/attempt/<int:attempt_id>/details')
@admin_required
def view_attempt_details(attempt_id):
    """View detailed answers for a specific attempt"""
    try:
        attempt = ScheduledQuizAttempt.query.get_or_404(attempt_id)
        quiz = attempt.quiz
        user = attempt.user
        
        # Get question-wise answers
        answers_dict = {ans.question_id: ans for ans in attempt.answers}
        
        questions_data = []
        for question in sorted(quiz.questions, key=lambda x: x.order_index):
            answer = answers_dict.get(question.id)
            
            # Parse user answer and correct answer
            user_answer = json.loads(answer.user_answer_json) if answer and answer.user_answer_json else None
            correct_answer = json.loads(question.correct_answer_json)
            
            # Format answers for display
            if question.question_type == 'mcq_single':
                options = json.loads(question.options_json)
                user_answer_display = options[user_answer] if user_answer is not None and user_answer < len(options) else 'Not answered'
                correct_answer_display = options[correct_answer] if correct_answer < len(options) else ''
            elif question.question_type == 'mcq_multiple':
                options = json.loads(question.options_json)
                user_answer_display = ', '.join([options[i] for i in (user_answer or []) if i < len(options)]) or 'Not answered'
                correct_answer_display = ', '.join([options[i] for i in correct_answer if i < len(options)])
            else:
                user_answer_display = str(user_answer) if user_answer is not None else 'Not answered'
                correct_answer_display = str(correct_answer)
            
            questions_data.append({
                'question': question,
                'user_answer': user_answer,
                'user_answer_display': user_answer_display,
                'correct_answer_display': correct_answer_display,
                'is_correct': answer.is_correct if answer else False,
                'points_earned': answer.points_earned if answer else 0
            })
        
        percentage = (attempt.score / attempt.total_points * 100) if attempt.total_points > 0 else 0
        
        return render_template('admin_attempt_details.html',
                             attempt=attempt,
                             quiz=quiz,
                             user=user,
                             questions_data=questions_data,
                             percentage=round(percentage, 1),
                             username=session.get('username'))
    except Exception as e:
        print(f"[ADMIN][ERROR] Error viewing attempt details: {e}")
        flash('Could not load attempt details.', 'danger')
        return redirect(url_for('quiz_analytics'))

# ============================================================================
# [MODULE 9] CONTEST SYSTEM ROUTES
# ============================================================================

@app.route('/admin/create-contest', methods=['POST'])
@admin_required
def create_contest():
    """Admin route to create a new contest"""
    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'message': 'Invalid request data'}), 400
        
        print(f"[CONTEST][DEBUG] Received data: {data}")
        
        title = data.get('title', '').strip()
        description = data.get('description', '').strip()
        material_id = data.get('material_id')
        start_time = data.get('start_time')
        end_time = data.get('end_time')
        duration_minutes = data.get('duration_minutes', 60)
        difficulty = data.get('difficulty', 'medium')
        total_questions = data.get('total_questions', 10)
        
        # Validation
        if not title:
            return jsonify({'success': False, 'message': 'Title is required'}), 400
        if not material_id:
            return jsonify({'success': False, 'message': 'Learning material is required'}), 400
        if not start_time:
            return jsonify({'success': False, 'message': 'Start time is required'}), 400
        if not end_time:
            return jsonify({'success': False, 'message': 'End time is required'}), 400
        
        try:
            material_id = int(material_id)
            material = LearningMaterial.query.get(material_id)
            if not material:
                return jsonify({'success': False, 'message': 'Material not found'}), 404
        except (ValueError, TypeError):
            return jsonify({'success': False, 'message': 'Invalid material ID'}), 400
        
        try:
            # Handle different datetime formats
            if 'Z' in start_time:
                start_time = datetime.fromisoformat(start_time.replace('Z', '+00:00'))
            else:
                start_time = datetime.fromisoformat(start_time)
            
            if 'Z' in end_time:
                end_time = datetime.fromisoformat(end_time.replace('Z', '+00:00'))
            else:
                end_time = datetime.fromisoformat(end_time)
        except (ValueError, AttributeError) as e:
            print(f"[CONTEST][ERROR] Date parsing error: {e}")
            return jsonify({'success': False, 'message': f'Invalid date format: {str(e)}'}), 400
        
        if start_time >= end_time:
            return jsonify({'success': False, 'message': 'End time must be after start time'}), 400
        
        if not (5 <= total_questions <= 30):
            return jsonify({'success': False, 'message': 'Number of questions must be between 5 and 30'}), 400
        
        if duration_minutes < 5:
            return jsonify({'success': False, 'message': 'Duration must be at least 5 minutes'}), 400
        
        # Note: Authentication and admin check already handled by @admin_required decorator
        # Get user_id from session (set by decorator)
        user_id = session.get('user_id')
        if not user_id:
            return jsonify({'success': False, 'message': 'User session not found. Please log in again.'}), 401
        
        # Create contest
        contest = Contest(
            title=title,
            description=description,
            material_id=material_id,
            created_by=user_id,
            start_time=start_time,
            end_time=end_time,
            duration_minutes=duration_minutes,
            difficulty=difficulty,
            total_questions=total_questions,
            is_active=True
        )
        db.session.add(contest)
        db.session.flush()  # Get contest.id
        
        # Generate questions
        print(f"[CONTEST][DEBUG] Starting question generation for contest {contest.id}")
        success, message = generate_contest_questions(contest.id, material_id, total_questions, difficulty)
        if not success:
            print(f"[CONTEST][ERROR] Question generation failed: {message}")
            db.session.rollback()
            return jsonify({'success': False, 'message': f'Failed to generate questions: {message}'}), 500
        
        print(f"[CONTEST][DEBUG] Question generation successful: {message}")
        
        db.session.commit()
        
        # Count questions generated
        questions_count = ContestQuestion.query.filter_by(contest_id=contest.id).count()
        
        return jsonify({
            'success': True,
            'message': 'Contest created successfully',
            'contest_id': contest.id,
            'questions_generated': questions_count
        })
    except Exception as e:
        error_msg = str(e)
        print(f"[CONTEST][ERROR] Error creating contest: {error_msg}")
        import traceback
        traceback.print_exc()
        db.session.rollback()
        
        # Provide more specific error messages
        if 'no such table' in error_msg.lower() or 'contest' in error_msg.lower():
            return jsonify({
                'success': False, 
                'message': 'Database tables not created. Please restart the application to create contest tables.'
            }), 500
        elif 'groq' in error_msg.lower() or 'api' in error_msg.lower():
            return jsonify({
                'success': False, 
                'message': 'Failed to generate questions. Please check your Groq API key and try again.'
            }), 500
        else:
            return jsonify({
                'success': False, 
                'message': f'Error creating contest: {error_msg}'
            }), 500

@app.route('/admin/contest/<int:contest_id>')
@admin_required
def get_contest(contest_id):
    """Get contest details for editing"""
    try:
        contest = Contest.query.get_or_404(contest_id)
        return jsonify({
            'success': True,
            'contest': {
                'id': contest.id,
                'title': contest.title,
                'description': contest.description,
                'material_id': contest.material_id,
                'start_time': contest.start_time.isoformat(),
                'end_time': contest.end_time.isoformat(),
                'duration_minutes': contest.duration_minutes,
                'total_questions': contest.total_questions,
                'difficulty': contest.difficulty
            }
        })
    except Exception as e:
        print(f"[CONTEST][ERROR] Error getting contest: {e}")
        return jsonify({'success': False, 'message': 'Error retrieving contest'}), 500

@app.route('/admin/contest/<int:contest_id>/update', methods=['PUT'])
@admin_required
def update_contest(contest_id):
    """Update an existing contest"""
    try:
        contest = Contest.query.get_or_404(contest_id)
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'message': 'Invalid request data'}), 400
        
        title = data.get('title', '').strip()
        description = data.get('description', '').strip()
        material_id = data.get('material_id')
        start_time = data.get('start_time')
        end_time = data.get('end_time')
        duration_minutes = data.get('duration_minutes', 60)
        difficulty = data.get('difficulty', 'medium')
        total_questions = data.get('total_questions', 10)
        
        # Validation
        if not title:
            return jsonify({'success': False, 'message': 'Title is required'}), 400
        if not material_id:
            return jsonify({'success': False, 'message': 'Learning material is required'}), 400
        if not start_time:
            return jsonify({'success': False, 'message': 'Start time is required'}), 400
        if not end_time:
            return jsonify({'success': False, 'message': 'End time is required'}), 400
        
        try:
            material_id = int(material_id)
            material = LearningMaterial.query.get(material_id)
            if not material:
                return jsonify({'success': False, 'message': 'Material not found'}), 404
        except (ValueError, TypeError):
            return jsonify({'success': False, 'message': 'Invalid material ID'}), 400
        
        try:
            if 'Z' in start_time:
                start_time = datetime.fromisoformat(start_time.replace('Z', '+00:00'))
            else:
                start_time = datetime.fromisoformat(start_time)
            
            if 'Z' in end_time:
                end_time = datetime.fromisoformat(end_time.replace('Z', '+00:00'))
            else:
                end_time = datetime.fromisoformat(end_time)
        except (ValueError, AttributeError) as e:
            print(f"[CONTEST][ERROR] Date parsing error: {e}")
            return jsonify({'success': False, 'message': f'Invalid date format: {str(e)}'}), 400
        
        if start_time >= end_time:
            return jsonify({'success': False, 'message': 'End time must be after start time'}), 400
        
        if not (5 <= total_questions <= 30):
            return jsonify({'success': False, 'message': 'Number of questions must be between 5 and 30'}), 400
        
        if duration_minutes < 5:
            return jsonify({'success': False, 'message': 'Duration must be at least 5 minutes'}), 400
        
        # Check if questions need to be regenerated
        questions_regenerated = False
        if (contest.total_questions != total_questions or 
            contest.material_id != material_id or 
            contest.difficulty != difficulty):
            # Delete existing questions
            ContestQuestion.query.filter_by(contest_id=contest.id).delete()
            db.session.flush()
            
            # Generate new questions
            print(f"[CONTEST][DEBUG] Regenerating questions for contest {contest.id}")
            success, message = generate_contest_questions(contest.id, material_id, total_questions, difficulty)
            if not success:
                print(f"[CONTEST][ERROR] Question regeneration failed: {message}")
                db.session.rollback()
                return jsonify({'success': False, 'message': f'Failed to regenerate questions: {message}'}), 500
            questions_regenerated = True
        
        # Update contest
        contest.title = title
        contest.description = description
        contest.material_id = material_id
        contest.start_time = start_time
        contest.end_time = end_time
        contest.duration_minutes = duration_minutes
        contest.difficulty = difficulty
        contest.total_questions = total_questions
        
        db.session.commit()
        
        questions_count = ContestQuestion.query.filter_by(contest_id=contest.id).count()
        
        return jsonify({
            'success': True,
            'message': 'Contest updated successfully',
            'questions_regenerated': questions_regenerated,
            'questions_count': questions_count
        })
    except Exception as e:
        error_msg = str(e)
        print(f"[CONTEST][ERROR] Error updating contest: {error_msg}")
        import traceback
        traceback.print_exc()
        db.session.rollback()
        return jsonify({
            'success': False, 
            'message': f'Error updating contest: {error_msg}'
        }), 500

@app.route('/admin/contest/<int:contest_id>/delete', methods=['DELETE'])
@admin_required
def delete_contest(contest_id):
    """Delete a contest and all related data"""
    try:
        contest = Contest.query.get_or_404(contest_id)
        
        # Delete related data
        attempts = ContestAttempt.query.filter_by(contest_id=contest_id).all()
        for attempt in attempts:
            ContestAnswer.query.filter_by(attempt_id=attempt.id).delete()
        ContestAttempt.query.filter_by(contest_id=contest_id).delete()
        ContestQuestion.query.filter_by(contest_id=contest_id).delete()
        ContestLeaderboard.query.filter_by(contest_id=contest_id).delete()
        
        # Delete the contest
        db.session.delete(contest)
        db.session.commit()
        
        print(f"[CONTEST] Deleted contest {contest_id}")
        return jsonify({
            'success': True,
            'message': 'Contest deleted successfully'
        })
    except Exception as e:
        error_msg = str(e)
        print(f"[CONTEST][ERROR] Error deleting contest: {error_msg}")
        import traceback
        traceback.print_exc()
        db.session.rollback()
        return jsonify({
            'success': False, 
            'message': f'Error deleting contest: {error_msg}'
            }), 500

@app.route('/contests')
@login_required
def contests_list():
    """View all contests (upcoming, ongoing, past)"""
    try:
        now = datetime.utcnow()
        
        # Get all active contests
        all_contests = Contest.query.filter_by(is_active=True).order_by(Contest.start_time.desc()).all()
        
        upcoming = []
        ongoing = []
        past = []
        
        for contest in all_contests:
            # Check if user has already attempted
            attempt = ContestAttempt.query.filter_by(
                contest_id=contest.id,
                user_id=session['user_id']
            ).first()
            
            contest_data = {
                'id': contest.id,
                'title': contest.title,
                'description': contest.description,
                'start_time': contest.start_time,
                'end_time': contest.end_time,
                'duration_minutes': contest.duration_minutes,
                'difficulty': contest.difficulty,
                'total_questions': contest.total_questions,
                'material': contest.material,
                'has_attempted': attempt is not None,
                'attempt_id': attempt.id if attempt else None
            }
            
            if now < contest.start_time:
                upcoming.append(contest_data)
            elif contest.start_time <= now <= contest.end_time:
                ongoing.append(contest_data)
            else:
                past.append(contest_data)
        
        return render_template('contests.html',
                             upcoming=upcoming,
                             ongoing=ongoing,
                             past=past,
                             username=session.get('username'))
    except Exception as e:
        print(f"[CONTEST][ERROR] Error loading contests: {e}")
        import traceback
        traceback.print_exc()
        flash('Could not load contests.', 'danger')
        return redirect(url_for('index'))

@app.route('/contests/<int:contest_id>/material')
@login_required
def contest_material_preview(contest_id):
    """View contest material before starting the quiz"""
    try:
        if 'user_id' not in session:
            flash('Please log in to view contest material.', 'warning')
            return redirect(url_for('login'))
        
        user_id = session['user_id']
        contest = Contest.query.get_or_404(contest_id)
        now = datetime.utcnow()
        
        # Check if contest has started
        if now < contest.start_time:
            flash('Contest has not started yet.', 'warning')
            return redirect(url_for('contests_list'))
        
        # Check if contest has ended
        if now > contest.end_time:
            flash('Contest has ended.', 'warning')
            return redirect(url_for('contests_list'))
        
        # Get the material associated with the contest
        print(f"[CONTEST][DEBUG] Contest ID: {contest_id}, Material ID: {contest.material_id}")
        
        if not contest.material_id:
            flash('Contest material is not available.', 'warning')
            return redirect(url_for('contests_list'))
        
        material = LearningMaterial.query.get(contest.material_id)
        if not material:
            print(f"[CONTEST][ERROR] Material with ID {contest.material_id} not found in database")
            flash('Contest material is not available.', 'warning')
            return redirect(url_for('contests_list'))
        
        return render_template('contest_material_preview.html',
                             contest=contest,
                             material=material,
                             username=session.get('username'))
    
    except Exception as e:
        error_msg = str(e)
        print(f"[CONTEST][ERROR] Error viewing contest material: {error_msg}")
        import traceback
        traceback.print_exc()
        flash('Could not load contest material.', 'danger')
        return redirect(url_for('contests_list'))

@app.route('/contests/<int:contest_id>/start', methods=['GET', 'POST'])
@login_required
def start_contest(contest_id):
    """Start or view contest quiz"""
    try:
        # Ensure user is logged in
        if 'user_id' not in session:
            flash('Please log in to start a contest.', 'warning')
            return redirect(url_for('login'))
        
        user_id = session['user_id']
        contest = Contest.query.get_or_404(contest_id)
        now = datetime.utcnow()
        
        # Security checks
        if now < contest.start_time:
            flash('Contest has not started yet.', 'warning')
            return redirect(url_for('contests_list'))
        
        if now > contest.end_time:
            flash('Contest has ended.', 'warning')
            return redirect(url_for('contests_list'))
        
        # Check if user already attempted
        existing_attempt = ContestAttempt.query.filter_by(
            contest_id=contest_id,
            user_id=user_id
        ).first()
        
        if existing_attempt and existing_attempt.is_completed:
            flash('You have already completed this contest.', 'info')
            return redirect(url_for('contest_results', contest_id=contest_id))
        
        if request.method == 'POST':
            # Submit contest answers
            data = request.get_json()
            if not data:
                return jsonify({'success': False, 'message': 'Invalid request data'}), 400
            
            answers = data.get('answers', [])
            if answers is None:
                answers = []
            elapsed_seconds = data.get('elapsed_seconds', 0)
            
            # Get or create attempt
            if existing_attempt:
                attempt = existing_attempt
                attempt.started_at = datetime.utcnow()
            else:
                attempt = ContestAttempt(
                    contest_id=contest_id,
                    user_id=user_id,
                    started_at=datetime.utcnow()
                )
                db.session.add(attempt)
                db.session.flush()
            
            # Get all questions
            questions = ContestQuestion.query.filter_by(contest_id=contest_id).order_by(ContestQuestion.order_index).all()
            
            if not questions:
                return jsonify({'success': False, 'message': 'Contest questions not found'}), 400
            
            total_score = 0
            total_points = sum(q.points for q in questions) if questions else 0
            
            # Evaluate answers
            for answer_data in answers:
                question_id = answer_data.get('question_id')
                user_answer = answer_data.get('answer')
                
                question = ContestQuestion.query.get(question_id)
                if not question:
                    continue
                
                # Evaluate answer - handle None values safely
                options = None
                if question.options_json:
                    try:
                        options = json.loads(question.options_json)
                    except (json.JSONDecodeError, TypeError):
                        options = None
                
                correct_answer = None
                if question.correct_answer_json:
                    try:
                        correct_answer = json.loads(question.correct_answer_json)
                    except (json.JSONDecodeError, TypeError):
                        print(f"[CONTEST][ERROR] Invalid correct_answer_json for question {question_id}")
                        continue
                else:
                    print(f"[CONTEST][ERROR] Missing correct_answer_json for question {question_id}")
                    continue
                
                # Evaluate answer
                evaluation = evaluate_answer({
                    'question': question.question_text,
                    'question_type': question.question_type,
                    'options': options,
                    'correct_answer': correct_answer
                }, user_answer)
                
                is_correct = evaluation.get('is_correct', False)
                points_earned = question.points if is_correct else 0
                total_score += points_earned
                
                # Save answer
                contest_answer = ContestAnswer(
                    attempt_id=attempt.id,
                    question_id=question_id,
                    user_answer_json=json.dumps(user_answer),
                    is_correct=is_correct,
                    points_earned=points_earned
                )
                db.session.add(contest_answer)
            
            # Update attempt
            attempt.score = total_score
            attempt.total_points = total_points
            attempt.is_completed = True
            attempt.submitted_at = datetime.utcnow()
            attempt.time_taken_seconds = int(elapsed_seconds)
            
            db.session.commit()
            
            # Update contest leaderboard
            update_contest_leaderboard(contest_id)
            
            print(f"[CONTEST] User {user_id} completed contest {contest_id}: {total_score}/{total_points}")
            
            return jsonify({
                'success': True,
                'message': 'Contest submitted successfully',
                'score': total_score,
                'total_points': total_points,
                'attempt_id': attempt.id
            })
        
        # GET request - show contest quiz
        if existing_attempt and existing_attempt.is_completed:
            return redirect(url_for('contest_results', contest_id=contest_id))
        
        # Get questions
        questions = ContestQuestion.query.filter_by(contest_id=contest_id).order_by(ContestQuestion.order_index).all()
        
        if not questions:
            flash('Contest questions not found.', 'danger')
            return redirect(url_for('contests_list'))
        
        # Prepare questions for frontend
        questions_data = []
        for q in questions:
            # Safely parse JSON fields - ensure options is always a list
            options = []
            if q.options_json:
                try:
                    parsed_options = json.loads(q.options_json)
                    # Ensure it's a list
                    if isinstance(parsed_options, list):
                        options = parsed_options
                    elif isinstance(parsed_options, dict):
                        # If it's a dict, convert to list if possible
                        options = list(parsed_options.values()) if parsed_options else []
                except (json.JSONDecodeError, TypeError) as e:
                    print(f"[CONTEST][WARN] Could not parse options_json for question {q.id}: {e}")
                    options = []
            
            # Parse correct answer
            correct_answer = None
            if q.correct_answer_json:
                try:
                    correct_answer = json.loads(q.correct_answer_json)
                except (json.JSONDecodeError, TypeError):
                    print(f"[CONTEST][WARN] Could not parse correct_answer_json for question {q.id}")
                    correct_answer = None
            
            q_data = {
                'id': q.id,
                'question': q.question_text,
                'type': q.question_type,
                'options': options,  # Always a list, never None
                'correct_answer': correct_answer,  # Add correct answer for evaluation
                'explanation': q.explanation or None,  # Add explanation for feedback
                'points': q.points,
                'difficulty': q.difficulty
            }
            questions_data.append(q_data)
        
        # Validate questions_data is not empty
        if not questions_data:
            flash('Contest questions are not properly formatted. Please contact an administrator.', 'danger')
            return redirect(url_for('contests_list'))
        
        # Calculate remaining time
        if existing_attempt:
            elapsed = (now - existing_attempt.started_at).total_seconds()
            remaining_seconds = max(0, (contest.duration_minutes * 60) - elapsed)
        else:
            remaining_seconds = contest.duration_minutes * 60
        
        return render_template('take_contest.html',
                             contest=contest,
                             questions=questions_data or [],  # Ensure it's never None
                             duration_minutes=contest.duration_minutes,
                             remaining_seconds=int(remaining_seconds),
                             username=session.get('username', 'User'))
    
    except Exception as e:
        error_msg = str(e)
        print(f"[CONTEST][ERROR] Error in start_contest: {error_msg}")
        import traceback
        traceback.print_exc()
        db.session.rollback()
        
        # Provide more specific error messages
        if 'user_id' in error_msg.lower() or 'session' in error_msg.lower():
            flash('Authentication error. Please log in again.', 'danger')
            return redirect(url_for('login'))
        elif 'not found' in error_msg.lower() or '404' in error_msg:
            flash('Contest not found.', 'danger')
            return redirect(url_for('contests_list'))
        elif 'questions' in error_msg.lower():
            flash('Contest questions are not available. Please contact an administrator.', 'danger')
            return redirect(url_for('contests_list'))
        else:
            flash(f'Could not start contest: {error_msg}', 'danger')
            return redirect(url_for('contests_list'))

@app.route('/contests/<int:contest_id>/results')
@login_required
def contest_results(contest_id):
    """View contest results and leaderboard"""
    try:
        contest = Contest.query.get_or_404(contest_id)
        
        # Get user's attempt
        attempt = ContestAttempt.query.filter_by(
            contest_id=contest_id,
            user_id=session['user_id'],
            is_completed=True
        ).first()
        
        if not attempt:
            flash('You have not completed this contest yet.', 'info')
            return redirect(url_for('contests_list'))
        
        # Get answers with questions
        answers_data = []
        for answer in attempt.answers:
            question = answer.question
            answers_data.append({
                'question': question.question_text,
                'question_type': question.question_type,
                'options': json.loads(question.options_json) if question.options_json else None,
                'correct_answer': json.loads(question.correct_answer_json),
                'user_answer': json.loads(answer.user_answer_json) if answer.user_answer_json else None,
                'is_correct': answer.is_correct,
                'explanation': question.explanation,
                'points_earned': answer.points_earned
            })
        
        # Get leaderboard
        leaderboard = ContestLeaderboard.query.filter_by(
            contest_id=contest_id
        ).order_by(ContestLeaderboard.rank.asc()).limit(100).all()
        
        leaderboard_data = []
        user_rank = None
        for entry in leaderboard:
            entry_data = {
                'rank': entry.rank,
                'username': entry.user.username,
                'score': entry.score,
                'time_taken': entry.time_taken_seconds
            }
            leaderboard_data.append(entry_data)
            if entry.user_id == session['user_id']:
                user_rank = entry.rank
        
        return render_template('contest_results.html',
                             contest=contest,
                             attempt=attempt,
                             answers=answers_data,
                             leaderboard=leaderboard_data,
                             user_rank=user_rank,
                             username=session.get('username'))
    
    except Exception as e:
        print(f"[CONTEST][ERROR] Error loading contest results: {e}")
        import traceback
        traceback.print_exc()
        flash('Could not load contest results.', 'danger')
        return redirect(url_for('contests_list'))

@app.route('/contests/<int:contest_id>/leaderboard')
@login_required
def contest_leaderboard(contest_id):
    """View contest leaderboard page"""
    try:
        contest = Contest.query.get_or_404(contest_id)
        
        # Get leaderboard
        leaderboard = ContestLeaderboard.query.filter_by(
            contest_id=contest_id
        ).order_by(ContestLeaderboard.rank.asc()).limit(100).all()
        
        leaderboard_data = []
        user_rank = None
        for entry in leaderboard:
            entry_data = {
                'rank': entry.rank,
                'username': entry.user.username,
                'score': entry.score,
                'time_taken': entry.time_taken_seconds
            }
            leaderboard_data.append(entry_data)
            if entry.user_id == session['user_id']:
                user_rank = entry.rank
        
        # Check if user has attempted
        user_attempt = ContestAttempt.query.filter_by(
            contest_id=contest_id,
            user_id=session['user_id'],
            is_completed=True
        ).first()
        
        return render_template('contest_leaderboard.html',
                             contest=contest,
                             leaderboard=leaderboard_data,
                             user_rank=user_rank,
                             has_attempted=user_attempt is not None,
                             username=session.get('username'))
    
    except Exception as e:
        print(f"[CONTEST][ERROR] Error loading contest leaderboard: {e}")
        import traceback
        traceback.print_exc()
        flash('Could not load contest leaderboard.', 'danger')
        return redirect(url_for('contests_list'))
@app.route('/api/contest-leaderboard/<int:contest_id>')
@login_required
def get_contest_leaderboard(contest_id):
    """Get contest leaderboard as JSON"""
    try:
        contest = Contest.query.get_or_404(contest_id)
        
        leaderboard = ContestLeaderboard.query.filter_by(
            contest_id=contest_id
        ).order_by(ContestLeaderboard.rank.asc()).limit(100).all()
        
        leaderboard_data = []
        for entry in leaderboard:
            leaderboard_data.append({
                'rank': entry.rank,
                'username': entry.user.username,
                'score': entry.score,
                'time_taken_seconds': entry.time_taken_seconds,
                'time_taken_formatted': f"{entry.time_taken_seconds // 60}m {entry.time_taken_seconds % 60}s"
            })
        
        return jsonify({
            'success': True,
            'leaderboard': leaderboard_data
        })
    except Exception as e:
        print(f"[CONTEST][ERROR] Error getting leaderboard: {e}")
        return jsonify({'success': False, 'message': 'Could not load leaderboard'}), 500

@app.route('/admin/contests')
@admin_required
def admin_contests():
    """Admin view of all contests"""
    try:
        contests = Contest.query.order_by(Contest.created_at.desc()).all()
        
        # Get all materials for dropdown
        materials = LearningMaterial.query.order_by(LearningMaterial.created_at.desc()).all()
        
        return render_template('admin_contests.html',
                             contests=contests,
                             materials=materials,
                             username=session.get('username'),
                             now=datetime.utcnow())
    except Exception as e:
        print(f"[ADMIN][ERROR] Error loading contests: {e}")
        flash('Could not load contests.', 'danger')
        return redirect(url_for('admin_dashboard'))

if __name__ == '__main__':
    # Set debug=False for production
    # Use host='0.0.0.0' to make accessible on your local network
    app.run(debug=True, host='0.0.0.0', port=5000)