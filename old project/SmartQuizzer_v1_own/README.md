# 🧠 SmartQuizzer

SmartQuizzer is an intelligent quiz application that generates personalized quizzes using Google's Gemini AI. The application allows users to create custom quizzes on any topic with varying difficulty levels and track their performance over time.

## ✨ Features

- **AI-Powered Quiz Generation**: Leverages Google Gemini API to create dynamic, topic-specific quiz questions
- **User Authentication**: Secure login and signup system with password reset functionality
- **Customizable Quizzes**: 
  - Choose any topic
  - Select difficulty level (Beginner, Intermediate, Advanced)
  - Specify class level (1st-12th, Undergraduate, Post Graduation)
  - Set number of questions (1-20)
- **Performance Tracking**: Track quiz scores and view historical performance data
- **Interactive UI**: Built with Streamlit for a smooth, responsive user experience
- **Data Persistence**: SQLite database for storing user data and quiz results

## 🛠️ Technologies Used

- **Python 3.x**
- **Streamlit**: Web application framework
- **Google Generative AI (Gemini)**: AI-powered question generation
- **SQLite3**: Database for user and performance data
- **Pandas**: Data manipulation and analysis
- **python-dotenv**: Environment variable management

## 📋 Prerequisites

Before running this application, ensure you have:

- Python 3.7 or higher installed
- A Google Gemini API key

## 🔑 Getting Your Gemini API Key

1. Visit [Google AI Studio](https://makersuite.google.com/app/apikey)
2. Sign in with your Google account
3. Click on "Get API Key" or "Create API Key"
4. Copy the generated API key
5. Keep this key secure and never share it publicly

## 📦 Installation

### Step 1: Clone or Download the Project

```bash
cd SmartQuizzer
```

### Step 2: Install Required Libraries

Install all the required Python packages using pip:

```bash
pip install streamlit
pip install google-generativeai
pip install python-dotenv
pip install pandas
```

Alternatively, you can create a `requirements.txt` file with the following content:

```
streamlit
google-generativeai
python-dotenv
pandas
```

Then install using:

```bash
pip install -r requirements.txt
```

### Step 3: Set Up Environment Variables

1. Create a `.env` file in the project root directory:

```bash
# On Windows
type nul > .env

# On Mac/Linux
touch .env
```

2. Open the `.env` file and add your Gemini API key:

```env
GEMINI_API_KEY=your_api_key_here
```

Replace `your_api_key_here` with the actual API key you obtained from Google AI Studio.

**Important**: Never commit your `.env` file to version control. Add it to `.gitignore`:

```bash
echo .env >> .gitignore
```

## 🚀 Running the Application

Once you've completed the installation and setup:

1. Navigate to the project directory:

```bash
cd SmartQuizzer
```

2. Run the Streamlit application:

```bash
streamlit run app.py
```

3. The application will automatically open in your default web browser at `http://localhost:8501`

4. If it doesn't open automatically, manually navigate to the URL shown in the terminal

## 📖 How to Use

### First Time Users

1. **Sign Up**: Create a new account with username, email, and password
2. **Login**: Use your credentials to log in
3. **Create Quiz**: 
   - Enter a topic (e.g., "Python Programming", "World History", "Biology")
   - Select your skill level
   - Optionally select your class level
   - Choose the number of questions
   - Click "Generate and Start Quiz"
4. **Take Quiz**: Answer the multiple-choice questions
5. **View Results**: See your score and performance statistics
6. **Track Progress**: Access your performance history from the main menu

### Returning Users

1. **Login**: Enter your username/email and password
2. **Choose Action**:
   - Start a new quiz
   - View your performance history
3. **Download Data**: Export your quiz performance as CSV

## 📁 Project Structure

```
SmartQuizzer/
│
├── app.py                 # Main Streamlit application
├── llm_generator.py       # Gemini API integration for question generation
├── quiz_data.py           # Static quiz data (fallback/examples)
├── .env                   # Environment variables (API keys)
├── quiz_app.db            # SQLite database (auto-generated)
├── README.md              # This file
└── __pycache__/           # Python cache files
```

## 🗄️ Database Schema

The application uses SQLite with two main tables:

### Users Table
- `username` (TEXT, PRIMARY KEY)
- `email` (TEXT, UNIQUE)
- `password` (TEXT)

### Performance Table
- `id` (INTEGER, PRIMARY KEY, AUTOINCREMENT)
- `username` (TEXT, FOREIGN KEY)
- `topic` (TEXT)
- `score` (INTEGER)
- `total_questions` (INTEGER)
- `timestamp` (DATETIME)

## 🔧 Configuration

### Gemini Model Configuration

The application uses the `gemini-2.5-flash` model by default. You can modify this in `llm_generator.py`:

```python
model = genai.GenerativeModel("gemini-2.5-flash")
```

### Quiz Settings

Modify quiz parameters in `app.py`:

- **Number of questions range**: Line 236 - `st.slider("🧾 Number of Questions", 1, 20, 5)`
- **Skill levels**: Line 225 - `st.selectbox("🎯 Skill Level", [...])`
- **Class levels**: Lines 227-232

## 🐛 Troubleshooting

### Common Issues

1. **API Key Error**
   - Ensure your `.env` file exists and contains the correct API key
   - Verify the API key is active in Google AI Studio
   - Check that `python-dotenv` is installed

2. **Module Not Found Error**
   - Run `pip install -r requirements.txt` to install all dependencies
   - Ensure you're using the correct Python environment

3. **Database Errors**
   - Delete `quiz_app.db` to reset the database
   - The application will recreate it on next run

4. **Quiz Generation Fails**
   - Check your internet connection
   - Verify your API key has not exceeded quota limits
   - Try a simpler topic or fewer questions

## 🔒 Security Notes

- **Never share your API key** publicly or commit it to version control
- The current implementation stores passwords in plain text - consider implementing password hashing (e.g., using `bcrypt`) for production use
- Add rate limiting to prevent API abuse
- Implement session management for better security

## 🚀 Future Enhancements

- Password hashing for improved security
- Support for multiple question types (True/False, Fill in the blanks)
- Quiz sharing functionality
- Leaderboard system
- Export quizzes to PDF
- Mobile-responsive design improvements
- Support for images in questions
- Timed quizzes
- Difficulty adaptation based on performance

## 📝 License

This project is open source and available for educational purposes.

## 🤝 Contributing

Contributions, issues, and feature requests are welcome! Feel free to check the issues page.

## 📧 Support

For support, please open an issue in the project repository or contact the maintainer.

---

**Happy Quizzing! 🎉**
