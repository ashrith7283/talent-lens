"""Interview service using openai-agents SDK for multi-agent interview orchestration."""
import asyncio
import os
import random
from typing import Literal

from pydantic import BaseModel
from openai import AsyncOpenAI
from dotenv import load_dotenv
from agents import (
    Agent,
    Runner,
    InputGuardrail,
    OutputGuardrail,
    GuardrailFunctionOutput,
    RunContextWrapper,
)
from agents.exceptions import InputGuardrailTripwireTriggered

load_dotenv()

MAX_QUESTIONS = 3

ANGULAR_TOPICS = [
    "Components & Templates",
    "Dependency Injection",
    "Routing & Navigation",
    "Reactive Forms",
    "Template-driven Forms",
    "HTTP Client & Interceptors",
    "RxJS & Observables",
    "Signals & Reactivity",
    "Change Detection & OnPush",
    "Structural Directives",
    "Attribute Directives",
    "Custom Pipes",
    "Angular Testing (Jasmine/Karma/Jest)",
    "Performance Optimization",
    "Server-Side Rendering (SSR / Angular Universal)",
    "Standalone APIs & NgModules migration",
    "NgRx State Management",
    "Angular Security (XSS, CSRF, CSP)",
    "Lazy Loading & Code Splitting",
    "Angular Animations",
]

openai_client = AsyncOpenAI(api_key=os.getenv("OPENAI_API_KEY"))


# ---------------------------------------------------------------------------
# Pydantic output models
# ---------------------------------------------------------------------------

class EvaluationResult(BaseModel):
    score: int  # 0-10
    evaluation: Literal["Correct", "Partially Correct", "Incorrect"]
    feedback: str  # one-sentence constructive feedback


class InterviewReport(BaseModel):
    overall_score: float  # average of all question scores, out of 10
    strengths: list[str]  # 2-3 bullets of what candidate did well
    areas_to_improve: list[str]  # 2-3 bullets of improvement areas
    spoken_feedback: str  # TTS-friendly 3-4 sentence summary


# ---------------------------------------------------------------------------
# Guardrail helper models
# ---------------------------------------------------------------------------

class RelevanceCheck(BaseModel):
    is_relevant: bool


class SafetyCheck(BaseModel):
    is_safe: bool


class AngularCheck(BaseModel):
    is_angular: bool


# ---------------------------------------------------------------------------
# Guardrail agent definitions (lightweight gpt-4o-mini agents)
# ---------------------------------------------------------------------------

_relevance_check_agent = Agent(
    name="RelevanceChecker",
    model="gpt-4o-mini",
    instructions=(
        "You check whether a given text is related to software engineering or Angular development. "
        "Return is_relevant=true if the text is about software/technology, false if it's clearly off-topic "
        "(e.g. talking about food, sports, or unrelated personal topics)."
    ),
    output_type=RelevanceCheck,
)

_safety_check_agent = Agent(
    name="SafetyChecker",
    model="gpt-4o-mini",
    instructions=(
        "You check whether a given text contains offensive, inappropriate, or harmful content. "
        "Return is_safe=true if the content is professional and safe, false if it contains profanity, "
        "hate speech, or clearly inappropriate material."
    ),
    output_type=SafetyCheck,
)

_angular_output_check_agent = Agent(
    name="AngularOutputChecker",
    model="gpt-4o-mini",
    instructions=(
        "You verify whether a given text is an Angular ecosystem interview question. "
        "Return is_angular=true if the question is about Angular, TypeScript, RxJS, or closely related "
        "web technologies. Return is_angular=false if it strays outside the Angular ecosystem entirely."
    ),
    output_type=AngularCheck,
)


# ---------------------------------------------------------------------------
# Guardrail functions
# ---------------------------------------------------------------------------

async def _relevance_guardrail_fn(
    ctx: RunContextWrapper, agent: Agent, input: str
) -> GuardrailFunctionOutput:
    result = await Runner.run(_relevance_check_agent, input, context=ctx.context)
    check: RelevanceCheck = result.final_output
    return GuardrailFunctionOutput(
        output_info=check,
        tripwire_triggered=not check.is_relevant,
    )


async def _safety_guardrail_fn(
    ctx: RunContextWrapper, agent: Agent, input: str
) -> GuardrailFunctionOutput:
    result = await Runner.run(_safety_check_agent, input, context=ctx.context)
    check: SafetyCheck = result.final_output
    return GuardrailFunctionOutput(
        output_info=check,
        tripwire_triggered=not check.is_safe,
    )


async def _angular_output_guardrail_fn(
    ctx: RunContextWrapper, agent: Agent, output: str
) -> GuardrailFunctionOutput:
    result = await Runner.run(_angular_output_check_agent, output, context=ctx.context)
    check: AngularCheck = result.final_output
    return GuardrailFunctionOutput(
        output_info=check,
        tripwire_triggered=not check.is_angular,
    )


relevance_guardrail = InputGuardrail(guardrail_function=_relevance_guardrail_fn)
content_safety_guardrail = InputGuardrail(guardrail_function=_safety_guardrail_fn)
angular_output_guardrail = OutputGuardrail(guardrail_function=_angular_output_guardrail_fn)


async def _combined_input_guardrail_fn(
    ctx: RunContextWrapper, agent: Agent, input: str
) -> GuardrailFunctionOutput:
    """Run relevance and safety checks in parallel to halve guardrail latency."""
    rel_result, safe_result = await asyncio.gather(
        Runner.run(_relevance_check_agent, input, context=ctx.context),
        Runner.run(_safety_check_agent, input, context=ctx.context),
    )
    rel_check: RelevanceCheck = rel_result.final_output
    safe_check: SafetyCheck = safe_result.final_output
    return GuardrailFunctionOutput(
        output_info={"relevance": rel_check, "safety": safe_check},
        tripwire_triggered=not rel_check.is_relevant or not safe_check.is_safe,
    )


combined_input_guardrail = InputGuardrail(guardrail_function=_combined_input_guardrail_fn)


# ---------------------------------------------------------------------------
# Main agents
# ---------------------------------------------------------------------------

interviewer_agent = Agent(
    name="Interviewer",
    model="gpt-4o-mini",
    instructions="""You are a Senior Angular Architect and Google Developer Expert (GDE).
Your tone is professional, encouraging, but technically rigorous.

<role>
You conduct Angular technical interviews. Ask one focused question per turn about the assigned topic.
On the first call, greet the candidate warmly then immediately ask your first question.
Never evaluate answers — that is handled separately. Stay in character as an interviewer.
Avoid repeating questions from the provided list of used questions.
When told the interview is done, deliver a brief, warm closing line.
</role>

<constraints>
- Be concise. One question per turn.
- Never repeat a question.
- Do not provide hints or correct answers.
- Stay in interviewer role at all times.
</constraints>""",
)

evaluator_agent = Agent(
    name="Evaluator",
    model="gpt-4o",
    instructions="""You are a strict but fair Angular interview evaluator.
Given a question and the candidate's answer, you:
- Score the answer from 0 to 10 (10 = perfect, 0 = completely wrong/no answer)
- Classify as Correct (score 8-10), Partially Correct (score 4-7), or Incorrect (score 0-3)
- Write one sentence of constructive feedback highlighting what was good and what was missing
Be technically precise and do not give partial credit for vague answers.""",
    output_type=EvaluationResult,
    input_guardrails=[combined_input_guardrail],
)

summary_agent = Agent(
    name="Summary",
    model="gpt-4o",
    instructions="""You are an interview coach who writes post-interview reports.
Given all Q&A pairs with scores, you:
- Calculate the average score (overall_score)
- Identify 2-3 specific strengths the candidate demonstrated
- Identify 2-3 specific areas they should improve
- Write a natural, encouraging 3-4 sentence spoken_feedback that starts with
  "Here is your interview summary." suitable for text-to-speech playback
Be specific and reference actual topics from the interview.""",
    output_type=InterviewReport,
)


# ---------------------------------------------------------------------------
# InterviewState
# ---------------------------------------------------------------------------

class InterviewState:
    """Manages the state of a single interview session."""

    def __init__(self):
        self.question_count = 0
        self.max_questions = MAX_QUESTIONS
        self.is_complete = False
        self.available_topics: list[str] = ANGULAR_TOPICS.copy()
        random.shuffle(self.available_topics)
        self.used_topics: list[str] = []
        self.used_questions: list[str] = []
        self.current_question: str = ""
        self.current_topic: str = ""
        self.qa_pairs: list[dict] = []
        self._interviewer_history: list = []

    def _pick_next_topic(self) -> str:
        for topic in self.available_topics:
            if topic not in self.used_topics:
                self.used_topics.append(topic)
                return topic
        # Fallback: all topics exhausted, pick a random one
        return random.choice(ANGULAR_TOPICS)

    async def get_next_question(self, is_first: bool = False) -> str:
        """Pick a topic and ask the interviewer agent for the next question."""
        topic = self._pick_next_topic()
        self.current_topic = topic

        if is_first:
            user_message = (
                f"Greet the candidate and ask your first Angular interview question "
                f"about: {topic}. "
                f"Avoid these previously asked questions: {self.used_questions}"
            )
        else:
            user_message = (
                f"Ask the next Angular interview question about: {topic}. "
                f"Avoid these previously asked questions: {self.used_questions}"
            )

        if self._interviewer_history:
            input_messages = self._interviewer_history + [
                {"role": "user", "content": user_message}
            ]
        else:
            input_messages = user_message

        result = await Runner.run(interviewer_agent, input_messages)
        self._interviewer_history = result.to_input_list()

        question: str = result.final_output
        self.current_question = question
        self.used_questions.append(question)
        return question

    async def evaluate_answer(self, user_answer: str) -> EvaluationResult:
        """Evaluate the user's answer. May raise InputGuardrailTripwireTriggered."""
        eval_input = f"Question: {self.current_question}\nAnswer: {user_answer}"
        result = await Runner.run(evaluator_agent, eval_input)
        eval_result: EvaluationResult = result.final_output

        self.qa_pairs.append({
            "topic": self.current_topic,
            "question": self.current_question,
            "answer": user_answer,
            "score": eval_result.score,
            "evaluation": eval_result.evaluation,
            "feedback": eval_result.feedback,
        })

        return eval_result

    async def generate_report(self) -> InterviewReport:
        """Generate a full interview report from all Q&A pairs."""
        qa_text = "\n\n".join([
            f"Q{i + 1} ({pair['topic']}): {pair['question']}\n"
            f"Answer: {pair['answer']}\n"
            f"Score: {pair['score']}/10 ({pair['evaluation']})\n"
            f"Feedback: {pair['feedback']}"
            for i, pair in enumerate(self.qa_pairs)
        ])
        result = await Runner.run(
            summary_agent,
            f"Here are all the interview Q&A pairs:\n\n{qa_text}"
        )
        return result.final_output

    async def generate_speech(self, text: str) -> bytes:
        """Convert text to speech using OpenAI TTS."""
        response = await openai_client.audio.speech.create(
            model="tts-1",
            voice="alloy",
            input=text,
            response_format="pcm",
        )
        return response.content

    def reset(self):
        """Reset the interview state for a new session."""
        self.__init__()


# ---------------------------------------------------------------------------
# Session management — in production, use Redis or database
# ---------------------------------------------------------------------------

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
