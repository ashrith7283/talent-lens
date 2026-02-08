import os
from dotenv import load_dotenv
from openai import AsyncOpenAI

# Load environment variables from .env file
load_dotenv()

client = AsyncOpenAI(api_key=os.getenv("OPENAI_API_KEY"))

class InterviewState:
    def __init__(self):
        self.question_count = 0
        self.max_questions = 3
        self.is_complete = False
        self.history = [
            {"role": "system", "content": (
                "You are a senior Angular Technical Interviewer. "
                "Ask 3 technical questions one by one. After the user answers, "
                "provide brief constructive feedback and move to the next question. "
                "Keep responses concise (only one sentence max users answer its correct or not) "
                "After 3 questions, say 'The interview is complete, thank you for your time!' and stop."
            )}
        ]

    async def get_next_question(self, user_text=None):
        """Get the next question or feedback from the AI interviewer."""
        if user_text:
            self.history.append({"role": "user", "content": user_text})
        
        if self.question_count >= self.max_questions:
            self.is_complete = True
            return "The interview is now complete. Thank you for your time!"

        response = await client.chat.completions.create(
            model="gpt-4o",
            messages=self.history,
            temperature=0.7
        )
        
        ai_message = response.choices[0].message.content
        self.history.append({"role": "assistant", "content": ai_message})
        self.question_count += 1
        return ai_message

    async def generate_speech(self, text: str) -> bytes:
        """Convert text to speech using OpenAI TTS."""
        response = await client.audio.speech.create(
            model="tts-1",
            voice="alloy",
            input=text,
            response_format="pcm"  # Raw PCM for WebRTC
        )
        return response.content

    def reset(self):
        """Reset the interview state for a new session."""
        self.__init__()


# Session management - in production, use Redis or database
interview_sessions: dict[str, InterviewState] = {}

def get_or_create_session(session_id: str) -> InterviewState:
    """Get existing session or create new one."""
    if session_id not in interview_sessions:
        interview_sessions[session_id] = InterviewState()
    return interview_sessions[session_id]

def remove_session(session_id: str):
    """Remove a session when interview ends."""
    if session_id in interview_sessions:
        del interview_sessions[session_id]