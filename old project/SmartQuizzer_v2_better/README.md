# Smart Quizzer - AI-Powered Quiz Platform

### 📋 Project Overview

**Smart Quizzer** is an intelligent, AI-powered quiz generation and management platform designed for educational institutions and learners. The system leverages Groq AI to automatically generate quizzes from learning materials (PDFs, text, URLs) and provides comprehensive analytics, feedback mechanisms, and administrative controls.

**Version:** 2.2  
**Technology Stack:** Flask, SQLAlchemy, Groq AI, SQLite

---

## 🎯 Key Features

### User Management
- Secure registration & authentication with password hashing
- Role-based access (Students & Administrators)
- Profile management with preferences

### Learning Material Management
- Multi-format support: PDF, Plain Text, URLs
- Upload, view, edit, and delete materials
- Material library organization

### AI-Powered Quiz Generation
- Automatic quiz generation from learning materials
- Multiple question types: MCQ (single/multiple), True/False, Short Answer
- Configurable difficulty levels (Easy, Medium, Hard)
- AI-powered answer grading and explanations
- Question feedback system

### Quiz Features
- Interactive quiz interface with navigation
- Real-time answer submission
- Time tracking and progress indicators
- Scheduled quizzes with time windows
- Attempt limits and duration controls

### Analytics & Leaderboard
- Personal performance dashboard
- Score trends and subject-wise analysis
- Global leaderboard with rankings
- Subject-based leaderboards
- Difficulty-based scoring system

### Admin Dashboard
- User and content management
- Question feedback review system
- Mark assignment for flagged questions
- Scheduled quiz management
- Comprehensive analytics and reporting
- System health monitoring

---

## 🚀 Setup & Installation

### Prerequisites

- **Python 3.8+** - [Download](https://www.python.org/downloads/)
- **pip** (comes with Python)
- **Groq API Key** - [Get free key](https://console.groq.com/)

### Quick Installation

#### 1. Clone/Download Project
```bash
git clone <repository-url>
cd SmartQuizzer_nikhil
```

#### 2. Create Virtual Environment
**Windows:**
```bash
python -m venv venv
venv\Scripts\activate
```

**macOS/Linux:**
```bash
python3 -m venv venv
source venv/bin/activate
```

#### 3. Install Dependencies
```bash
pip install -r requirements.txt
```

**Main Dependencies:** Flask, SQLAlchemy, Groq, PyMuPDF, BeautifulSoup4, Spacy, NLTK

#### 4. Configure Environment
Create `.env` file:
```env
SECRET_KEY=your-secret-key-here
GROQ_API_KEY=your-groq-api-key-here
```

**Get Groq API Key:** Visit [console.groq.com](https://console.groq.com/) → Create API Key

**Generate Secret Key:**
```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

#### 5. Initialize Database
```bash
python
>>> from app import app, db
>>> app.app_context().push()
>>> db.create_all()
>>> exit()
```

#### 6. Create Admin User (Optional)
```bash
python
>>> from app import app, db, User
>>> from werkzeug.security import generate_password_hash
>>> app.app_context().push()
>>> admin = User(username='admin', email='admin@example.com', 
                 password=generate_password_hash('admin123'), is_admin=True)
>>> db.session.add(admin)
>>> db.session.commit()
>>> exit()
```

#### 7. Run Application
```bash
python app.py
```

#### 8. Access Application
- **Main App:** `http://localhost:5000`
- **Admin Dashboard:** `http://localhost:5000/admin/login`
- **Default Admin:** admin@example.com / admin123

---

### 🔧 Troubleshooting

| Issue | Solution |
|-------|----------|
| `ModuleNotFoundError` | Activate venv and run `pip install -r requirements.txt` |
| Database errors | Delete `quiz.db` and reinitialize database |
| API key errors | Verify Groq API key in `.env` file |
| Port 5000 in use | Change port in `app.py`: `app.run(port=5001)` |
| Spacy/NLTK errors | Run `python -m spacy download en_core_web_sm` |

---

## 📊 Database Schema

### Core Models

**User** - Authentication and user info  
**Profile** - User preferences and interests  
**LearningMaterial** - Uploaded content (PDF/text/URL)  
**QuizAttempt** - Quiz completion records  
**QuizAnswer** - Individual question responses  
**QuestionFeedback** - Flagged questions and feedback  
**Leaderboard** - Global rankings  
**SubjectLeaderboard** - Subject-specific rankings  
**ScheduledQuiz** - Admin-created quizzes  
**QuizQuestion** - Questions for scheduled quizzes  
**ScheduledQuizAttempt** - Scheduled quiz attempts  
**ScheduledQuizAnswer** - Answers for scheduled quizzes

---

## 👥 User Roles & Permissions

### Student Role
✅ Register, login, upload materials  
✅ Generate and take AI quizzes  
✅ Take scheduled quizzes  
✅ View analytics and leaderboard  
✅ Flag questions and provide feedback  
❌ Access admin dashboard  
❌ Create scheduled quizzes  

### Administrator Role
✅ All student permissions  
✅ Access admin dashboard  
✅ Manage users and content  
✅ Review and resolve flagged questions  
✅ Assign extra marks  
✅ Create and manage scheduled quizzes  
✅ View system analytics  
✅ Export data  

---

## 🔄 Quick Start Workflow

### For Students
1. Register at `http://localhost:5000/register`
2. Upload learning material (PDF/text/URL)
3. Generate quiz from material
4. Take quiz and view results
5. Check leaderboard ranking

### For Administrators
1. Login at `http://localhost:5000/admin/login`
2. View dashboard statistics
3. Review flagged questions
4. Create scheduled quizzes
5. Monitor user performance
6. Manage content and users

---

## 📡 Key API Endpoints

### Authentication
- `POST /register` - User registration
- `POST /login` - User login
- `GET /logout` - User logout

### Quiz Management
- `POST /api/generate-quiz` - Generate AI quiz
- `POST /api/save-attempt` - Save quiz attempt
- `POST /api/submit-feedback` - Submit question feedback
- `GET /api/history` - Get quiz history

### Material Management
- `POST /upload-material` - Upload new material
- `GET /materials` - View all materials
- `GET /material/<id>` - View specific material

### Leaderboard
- `GET /leaderboard` - View leaderboard page
- `GET /api/leaderboard` - Get top 100 users

### Admin Routes
- `GET /admin` - Admin dashboard
- `POST /admin/resolve-feedback/<id>` - Resolve feedback
- `POST /admin/assign-extra/<id>` - Assign extra marks
- `POST /admin/quiz/create` - Create scheduled quiz
- `GET /admin/quiz/<id>/attempts` - View quiz attempts

### Scheduled Quizzes
- `GET /scheduled-quizzes` - View available quizzes
- `GET /scheduled-quiz/<id>/start` - Start quiz
- `POST /scheduled-quiz/<id>/start` - Submit answers
- `GET /scheduled-quiz/<id>/results` - View results

---

## 🔐 Security Features

- **Password Security:** PBKDF2-SHA256 hashing
- **Session Management:** Secure session cookies
- **Access Control:** Role-based permissions with decorators
- **Input Validation:** Server-side validation, SQL injection prevention
- **File Upload Security:** Type validation, secure filenames, size limits

---

## 🏗️ Technology Stack

**Backend:** Flask 2.x, SQLAlchemy, SQLite  
**AI Engine:** Groq API  
**Authentication:** Flask Sessions, Werkzeug Security  
**File Processing:** PyMuPDF (PDF), BeautifulSoup4 (Web scraping)  
**Frontend:** Jinja2, Vanilla CSS/JS, Chart.js  
**NLP:** Spacy, NLTK  

---

## 📈 Analytics & Reporting

### Student Analytics
- Total quizzes and average scores
- Performance trends over time
- Subject-wise breakdown
- Time spent metrics

### Admin Analytics
- Total users and quiz statistics
- Popular topics and subjects
- Flagged question metrics
- User growth trends
- System performance monitoring

---

## 📦 Production Deployment

For production environments:

1. Use PostgreSQL/MySQL instead of SQLite
2. Generate strong `SECRET_KEY`
3. Disable debug mode in `app.py`
4. Use production WSGI server (Gunicorn)
5. Set up HTTPS with SSL certificates
6. Configure regular database backups
7. Set up monitoring and logging

**Example with Gunicorn:**
```bash
pip install gunicorn
gunicorn -w 4 -b 0.0.0.0:8000 app:app
```

---

## 🔮 Future Enhancements

### Completed ✅
- Leaderboard and ranking system (v2.1)
- Scheduled quiz system (v2.2)
- Subject-based leaderboards (v2.2)
- Question bank management (v2.2)

### Planned 🚧
- Real-time notifications
- Multi-language support
- Badge system (Gold/Silver/Bronze)
- PostgreSQL/MySQL support
- Mobile application
- Video-based learning materials
- LMS platform integration

---

## 📝 Changelog

### Version 2.2 (Current)
- ✨ Scheduled Quiz System with time-based availability
- ✨ Quiz Analytics Dashboard
- ✨ Subject-Based Leaderboards
- ✨ Enhanced Admin Features
- ✨ Health check endpoint
- 🐛 Bug fixes and performance improvements

### Version 2.1
- ✨ Complete Leaderboard & Ranking System
- ✨ Difficulty-based scoring
- ✨ Medal badges for top performers
- 🎨 Beautiful responsive UI

### Version 2.0
- ✨ Redesigned Question Feedback system
- ✨ Mark assignment functionality
- ✨ Improved admin dashboard

### Version 1.0
- Initial release with core features

---

## 🧪 Testing Checklist

### User Features
- [ ] Registration and login
- [ ] Material upload (PDF/text/URL)
- [ ] Quiz generation and taking
- [ ] Scheduled quiz participation
- [ ] Question flagging
- [ ] Profile management
- [ ] Leaderboard viewing

### Admin Features
- [ ] Dashboard access
- [ ] Feedback management
- [ ] User management
- [ ] Scheduled quiz creation
- [ ] Analytics viewing
- [ ] Data export

---

## 📞 Support & Contact

For issues, questions, or feature requests:
- **Email:** support@smartquizzer.com
- **Documentation:** [Wiki/Docs Link]
- **Issue Tracker:** [GitHub Issues Link]

---

## 📄 License

[Specify License - MIT, Apache, etc.]

---

## 👏 Acknowledgments

- **Groq AI** - For powerful language model API
- **Flask Community** - For excellent web framework
- **Contributors** - [List contributors]

---

**Built with ❤️ for better education**
