
import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from groq import Groq

# Load environment variables from backend/.env
load_dotenv(
    Path(__file__).resolve().parent / ".env",
    override=True
)

app = FastAPI(
    title="Proactive Personal AI Assistant",
    description="An AI assistant that monitors emails and manages tasks proactively.",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ChatRequest(BaseModel):
    message: str


@app.get("/")
def home():
    return {
        "message": "Welcome to Proactive Personal AI Assistant",
        "status": "running"
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "application": "GoTec AI Assistant"
    }


@app.post("/chat")
def chat(request: ChatRequest):
    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="Groq API key is not configured."
        )

    try:
        client = Groq(api_key=api_key)

        response = client.chat.completions.create(
            model=os.getenv(
                "GROQ_MODEL",
                "llama-3.3-70b-versatile"
            ),
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a helpful Proactive Personal AI Assistant. "
                        "Help users organize tasks, understand deadlines, "
                        "and draft professional email replies. "
                        "Do not claim to have read emails or accessed Gmail "
                        "unless that integration is actually available."
                    )
                },
                {
                    "role": "user",
                    "content": request.message
                }
            ],
            temperature=0.3
        )

        return {
            "reply": response.choices[0].message.content
        }

    except HTTPException:
        raise

    except Exception as e:
        print("GROQ ERROR:", type(e).__name__, str(e))

        raise HTTPException(
            status_code=502,
            detail="Unable to get a response from the AI service."
        )
