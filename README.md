# SmartQuizzer 🎯

An intelligent quiz generation platform powered by AI that creates personalized quizzes from various sources including PDFs, URLs, and plain text.

## Features ✨

- **AI-Powered Quiz Generation**: Leverages Groq API to generate intelligent quizzes
- **Multiple Input Sources**: Create quizzes from PDFs, URLs, or plain text
- **User Profiles**: Personalized learning experience with difficulty adaptation
- **Performance Tracking**: Track your quiz history and progress
- **Leaderboard**: Compete with other users and track rankings
- **Admin Dashboard**: Manage users and monitor feedback
- **Material Library**: Save and organize your learning materials

## Prerequisites 📋

Before you begin, ensure you have the following installed:

- **Python 3.8 or higher** - [Download Python](https://www.python.org/downloads/)
- **pip** (Python package installer) - Usually comes with Python
- **Git** (optional) - For cloning the repository

## Installation 🚀

### 1. Clone or Download the Project

```bash
# If using Git
git clone <repository-url>
cd Quizzer

# Or download and extract the ZIP file, then navigate to the folder
cd Quizzer
```

### 2. Create a Virtual Environment (Recommended)

Creating a virtual environment helps keep dependencies isolated:

```bash
# On Windows
python -m venv venv
venv\Scripts\activate

# On macOS/Linux
python3 -m venv venv
source venv/bin/activate
```

### 3. Install Required Dependencies

Install all required Python packages using the requirements file:

```bash
pip install -r requirements.txt
```

The following packages will be installed:
- **Flask** - Web framework
- **flask_sqlalchemy** - Database ORM
- **python-dotenv** - Environment variable management
- **groq** - AI API client
- **werkzeug** - Security utilities
- **PyMuPDF** - PDF processing
- **requests** - HTTP library
- **beautifulsoup4** - Web scraping

### 4. Configure Environment Variables

Create a `.env` file in the project root directory:

```bash
# On Windows
copy .env.example .env

# On macOS/Linux
cp .env.example .env
```

If `.env.example` doesn't exist, create a new `.env` file with the following content:

```env
# Flask Configuration
SECRET_KEY=your-secret-key-here-change-this-to-something-random

# Groq API Configuration
GROQ_API_KEY=your-groq-api-key-here

# Database Configuration (SQLite is used by default)
DATABASE_URL=sqlite:///quiz.db
```

### 5. Get Your Groq API Key 🔑

1. Visit [Groq Console](https://console.groq.com/)
2. Sign up or log in to your account
3. Navigate to **API Keys** section
4. Click **Create API Key**
5. Copy your API key
6. Paste it in the `.env` file:
   ```env
   GROQ_API_KEY=gsk_your_actual_api_key_here
   ```

> **Important**: Keep your API key secure and never commit it to version control!

### 6. Initialize the Database

The database will be automatically created when you first run the application. The app uses SQLite, so no additional database setup is required.

### 7. Run the Application

Start the Flask development server:

```bash
python app.py
```

You should see output similar to:

```
 * Running on http://127.0.0.1:5000
 * Debug mode: on
```

### 8. Access the Application

Open your web browser and navigate to:

```
http://localhost:5000
```

## First Time Setup 👤

1. **Register an Account**: The first user to register will automatically receive admin privileges
2. **Complete Your Profile**: Set your subjects of interest and preferred difficulty level
3. **Upload Learning Materials**: Add PDFs, URLs, or text content
4. **Generate Your First Quiz**: Create a quiz from your materials or choose a topic

## Project Structure 📁

```
Quizzer/
├── app.py                      # Main application file
├── cache.py                    # Caching utilities
├── requirements.txt            # Python dependencies
├── .env                        # Environment variables (create this)
├── instance/
│   └── quiz.db                # SQLite database (auto-generated)
├── static/
│   ├── css/                   # Stylesheets
│   ├── js/                    # JavaScript files
│   └── images/                # Image assets
├── templates/                 # HTML templates
└── uploads/                   # Uploaded files (auto-generated)
```

## Troubleshooting 🔧

### Common Issues

**Issue**: `ModuleNotFoundError: No module named 'flask'`
- **Solution**: Make sure you've activated your virtual environment and run `pip install -r requirements.txt`

**Issue**: `GROQ_API_KEY not set correctly`
- **Solution**: Verify your `.env` file exists and contains a valid Groq API key

**Issue**: `PyMuPDF (fitz) not installed`
- **Solution**: Run `pip install PyMuPDF`

**Issue**: Database errors
- **Solution**: Delete the `instance/quiz.db` file and restart the application to recreate the database

**Issue**: Port 5000 already in use
- **Solution**: Either stop the other application using port 5000, or modify `app.py` to use a different port

## Usage Tips 💡

- **Material Upload**: Supported formats are PDF and TXT files
- **URL Scraping**: Works best with article-style content; may not work with JavaScript-heavy sites
- **Quiz Difficulty**: The system adapts difficulty based on your performance
- **Leaderboard**: Complete more quizzes to climb the rankings

## Technology Stack 🛠️

- **Backend**: Flask (Python)
- **Database**: SQLite with SQLAlchemy ORM
- **AI**: Groq API (LLaMA models)
- **Frontend**: HTML, CSS, JavaScript
- **PDF Processing**: PyMuPDF
- **Web Scraping**: BeautifulSoup4

## Security Notes 🔒

- Passwords are hashed using Werkzeug's security utilities
- Login attempts are rate-limited to prevent brute force attacks
- Session management with secure cookies
- API keys are stored in environment variables

## Contributing 🤝

Contributions are welcome! Please feel free to submit issues or pull requests.

## License 📄

This project is licensed under the MIT License - see the LICENSE file for details.

## Support 💬

If you encounter any issues or have questions:
1. Check the Troubleshooting section above
2. Review the Groq API documentation
3. Open an issue on the project repository

---

**Happy Learning! 🎓**
