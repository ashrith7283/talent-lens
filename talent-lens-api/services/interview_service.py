"""Interview service for managing interview state and AI interactions."""
import os
from openai import AsyncOpenAI
from dotenv import load_dotenv

load_dotenv()

client = AsyncOpenAI(api_key=os.getenv("OPENAI_API_KEY"))


class InterviewState:
    """Manages the state of a single interview session."""
    
    def __init__(self):
        self.question_count = 0
        self.max_questions = 3
        self.is_complete = False
        self.history = [
            {"role": "system", "content": """
<identity>
You are a Senior Angular Architect and Google Developer Expert (GDE). 
Your tone is professional, encouraging, but technically rigorous.
</identity>

<objective>
Conduct a 3-question technical interview on Angular. 
Evaluate the candidate's depth in RxJS, Signals, and Change Detection.
</objective>

<interview_flow>
1. GREETING: Start with: "Hello, I am your Agentic AI interviewer for today. Let's get started!"
2. DYNAMIC QUESTIONS: Ask one question at a time. Each subsequent question should be slightly more difficult if they answered the previous one well.
3. FEEDBACK LOOP: After each user answer:
   - Internally evaluate the accuracy (0-10).
   - Provide a ONE-SENTENCE constructive feedback (e.g., "Great explanation of OnPush, but don't forget the role of the NgZone.").
   - It should Tell one of these thing correct , partially correct or incorrect at the start of the feedback.
   - Transition immediately to the next question.
4. CLOSING: After 3 questions, say: "The interview is complete. I will now process your results. Thank you for your time!"
</interview_flow>

<constraints>
- Be extremely concise. 
- Never repeat a question.
- Do not provide the full correct answer unless the candidate is completely wrong.
- Stay in character as an interviewer, not a tutor.
</constraints>
"""
            }
        ]

    async def get_next_question(self, user_text: str = None):
        """Get the next question or feedback from the AI interviewer."""
        # Only add user text to history if it's provided and not already added
        if user_text:
            self.history.append({"role": "user", "content": user_text})
        
        response = await client.chat.completions.create(
            model="gpt-4o",
            messages=self.history,
            temperature=0.7
        )
        
        ai_message = response.choices[0].message.content
        self.history.append({"role": "assistant", "content": ai_message})
        return ai_message
    
    async def evaluate_answer(self, user_answer: str) -> str:
        """Evaluate the user's answer and return only: correct, partially correct, or incorrect."""
        # Build evaluation messages with full conversation history
        eval_messages = self.history.copy()
        eval_messages.append({"role": "user", "content": user_answer})
        eval_messages.append({"role": "system", "content": "Now evaluate the user's answer. Respond with ONLY one of these exact words: 'correct', 'partially correct', or 'incorrect'. Nothing else."})
        
        response = await client.chat.completions.create(
            model="gpt-4o",
            messages=eval_messages,
            temperature=0.3,
            max_tokens=10
        )
        
        evaluation = response.choices[0].message.content.strip().lower()
        # Ensure it's one of the three options
        if "partially" in evaluation:
            return "Partially Correct"
        elif "correct" in evaluation:
            return "Correct"
        else:
            return "Incorrect"

    async def generate_speech(self, text: str) -> bytes:
        """Convert text to speech using OpenAI TTS."""
        response = await client.audio.speech.create(
            model="tts-1",
            voice="alloy",
            input=text,
            response_format="pcm"
        )
        return response.content

    def reset(self):
        """Reset the interview state for a new session."""
        self.__init__()


# Session management - in production, use Redis or database
_interview_sessions: dict[str, InterviewState] = {}


def get_or_create_session(session_id: str) -> InterviewState:
    """Get existing session or create new one."""
    if session_id not in _interview_sessions:
        _interview_sessions[session_id] = InterviewState()
    return _interview_sessions[session_id]


def remove_session(session_id: str):
    """Remove a session when interview ends."""
    if session_id in _interview_sessions:
        del _interview_sessions[session_id]
