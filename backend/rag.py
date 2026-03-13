"""
MediCall — RAG System using ChromaDB + Sentence-Transformers
Stores medical appointment knowledge: doctor schedules, policies, FAQs.
Retrieves top-k chunks for context injection into the LLM prompt.
"""

import json
import os
from pathlib import Path
from typing import Optional

import chromadb
from chromadb.config import Settings
from loguru import logger
from sentence_transformers import SentenceTransformer


# ─── Knowledge Base ────────────────────────────────────────────────────────────

KNOWLEDGE_BASE = [
    # Doctor Profiles
    {
        "id": "doc_smith",
        "text": "Doctor Smith specializes in General Practice. Available Monday through Friday, 9 AM to 5 PM. Accepts new patients. Commonly treats: annual checkups, flu, cold, blood pressure, diabetes management. No Saturday appointments.",
        "category": "doctor_profile",
        "doctor": "Dr. Smith",
    },
    {
        "id": "doc_johnson",
        "text": "Doctor Johnson is a Cardiologist. Available Tuesday, Wednesday, and Thursday. Requires referral for new cardiac patients. Specializes in heart disease, hypertension, arrhythmia. Book at least 48 hours in advance.",
        "category": "doctor_profile",
        "doctor": "Dr. Johnson",
    },
    {
        "id": "doc_williams",
        "text": "Doctor Williams specializes in Pediatrics, seeing patients from newborns to age 18. Available Monday, Wednesday, Friday, and Saturday mornings. Vaccinations and well-child visits available same week.",
        "category": "doctor_profile",
        "doctor": "Dr. Williams",
    },
    {
        "id": "doc_davis",
        "text": "Doctor Davis is an Orthopedic surgeon. Appointment types: consultation, follow-up, and pre-surgery. Available Monday through Thursday. X-ray facility on-site. Walk-in urgent ortho care Thursday afternoons.",
        "category": "doctor_profile",
        "doctor": "Dr. Davis",
    },
    {
        "id": "doc_martinez",
        "text": "Doctor Martinez is a Dermatologist. Treats skin conditions, acne, eczema, skin cancer screenings. Available Monday, Tuesday, Thursday. Telehealth appointments available. Book 3-5 days in advance recommended.",
        "category": "doctor_profile",
        "doctor": "Dr. Martinez",
    },

    # Appointment Policies
    {
        "id": "policy_cancel",
        "text": "Cancellation policy: Please cancel at least 24 hours before your appointment to avoid a cancellation fee. Same-day cancellations may incur a $25 fee. Emergency cancellations are reviewed case by case.",
        "category": "policy",
    },
    {
        "id": "policy_late",
        "text": "Late arrival policy: Patients arriving more than 15 minutes late may need to reschedule. We will try to accommodate late patients but cannot guarantee the appointment slot will be held.",
        "category": "policy",
    },
    {
        "id": "policy_insurance",
        "text": "Insurance: We accept most major insurance plans including Blue Cross, Aetna, Cigna, UnitedHealth, and Medicare. Please bring your insurance card to the appointment. Co-pays are due at time of service.",
        "category": "policy",
    },
    {
        "id": "policy_new_patient",
        "text": "New patient visits: First-time patients should arrive 15 minutes early to complete intake forms. Bring photo ID, insurance card, and list of current medications. New patient appointments are 45-60 minutes.",
        "category": "policy",
    },
    {
        "id": "policy_referral",
        "text": "Referrals: For specialist visits (Cardiology, Orthopedics), a referral from your primary care physician may be required by your insurance. Check with your insurance before booking specialist appointments.",
        "category": "policy",
    },

    # FAQ
    {
        "id": "faq_emergency",
        "text": "Medical emergencies: If you are experiencing a medical emergency such as chest pain, difficulty breathing, stroke symptoms, severe bleeding, or loss of consciousness, please call 911 immediately or go to the nearest emergency room. Do not wait for an appointment.",
        "category": "faq",
    },
    {
        "id": "faq_prescription",
        "text": "Prescription refills: Prescription refills can be requested through your patient portal or by calling the pharmacy directly. Allow 2-3 business days for refill processing. Controlled substances require an in-person visit.",
        "category": "faq",
    },
    {
        "id": "faq_telehealth",
        "text": "Telehealth options: Video appointments are available with Doctor Martinez (dermatology) and Doctor Smith (general practice follow-ups). Telehealth visits require a smartphone or computer with a camera. Same insurance coverage applies.",
        "category": "faq",
    },
    {
        "id": "faq_lab_results",
        "text": "Lab results: Results are typically available within 3-5 business days. You will receive a notification through the patient portal. If results require urgent attention, the doctor's office will call you directly.",
        "category": "faq",
    },
    {
        "id": "faq_hours",
        "text": "Clinic hours: Monday through Friday 8 AM to 6 PM. Saturday 9 AM to 1 PM for Pediatrics only. Closed Sundays and major holidays. After-hours urgent care is available at City Urgent Care, 123 Main Street.",
        "category": "faq",
    },

    # Appointment Types
    {
        "id": "appt_types",
        "text": "Appointment types available: Annual physical exam (60 min), Sick visit or follow-up (20-30 min), New patient consultation (45-60 min), Specialist consultation (30-45 min), Vaccination or injection (15 min), Telehealth video visit (20-30 min).",
        "category": "appointment_info",
    },
    {
        "id": "appt_preparation",
        "text": "Appointment preparation: Fasting required for bloodwork (nothing to eat or drink for 8-12 hours). Wear comfortable clothing for physical exams. Bring list of all medications including supplements and over-the-counter drugs.",
        "category": "appointment_info",
    },

    # Contact Info
    {
        "id": "contact_info",
        "text": "Contact information: MediCall Clinic, 456 Health Avenue, Medical District. Phone: (555) 867-5309. Fax: (555) 867-5310. Patient Portal: myclinic.medicall.com. For appointment questions, this voice agent is available 24/7.",
        "category": "contact",
    },
]


# ─── ChromaDB RAG System ───────────────────────────────────────────────────────

class RAGSystem:
    """Local ChromaDB RAG for medical appointment knowledge retrieval."""

    def __init__(
        self,
        db_path: str = "data/chroma_db",
        collection_name: str = "medicall_knowledge",
        model_name: str = "all-MiniLM-L6-v2",
        top_k: int = 3,
    ):
        self.db_path = db_path
        self.collection_name = collection_name
        self.model_name = model_name
        self.top_k = top_k
        self._client: Optional[chromadb.Client] = None
        self._collection = None
        self._embedder: Optional[SentenceTransformer] = None

    def _get_embedder(self) -> SentenceTransformer:
        if self._embedder is None:
            logger.info(f"Loading embedding model: {self.model_name}")
            self._embedder = SentenceTransformer(self.model_name)
        return self._embedder

    def initialize(self):
        """Initialize ChromaDB client and load knowledge base."""
        os.makedirs(self.db_path, exist_ok=True)

        self._client = chromadb.PersistentClient(
            path=self.db_path,
            settings=Settings(anonymized_telemetry=False),
        )

        # Get or create collection
        existing = [c.name for c in self._client.list_collections()]
        if self.collection_name in existing:
            self._collection = self._client.get_collection(self.collection_name)
            logger.info(
                f"Loaded existing ChromaDB collection '{self.collection_name}' "
                f"with {self._collection.count()} documents"
            )
        else:
            self._collection = self._client.create_collection(
                name=self.collection_name,
                metadata={"hnsw:space": "cosine"},
            )
            self._ingest_knowledge_base()

    def _ingest_knowledge_base(self):
        """Embed and store all knowledge base entries."""
        embedder = self._get_embedder()

        texts = [item["text"] for item in KNOWLEDGE_BASE]
        ids = [item["id"] for item in KNOWLEDGE_BASE]
        metadatas = [
            {k: v for k, v in item.items() if k not in ("id", "text")}
            for item in KNOWLEDGE_BASE
        ]

        logger.info(f"Embedding {len(texts)} knowledge base entries...")
        embeddings = embedder.encode(texts, show_progress_bar=False).tolist()

        self._collection.add(
            ids=ids,
            documents=texts,
            embeddings=embeddings,
            metadatas=metadatas,
        )
        logger.info(f"ChromaDB populated with {len(texts)} documents")

    def add_documents(self, documents: list[dict]):
        """Add new documents to the knowledge base at runtime."""
        if not self._collection:
            raise RuntimeError("RAG system not initialized")

        embedder = self._get_embedder()
        texts = [d["text"] for d in documents]
        ids = [d["id"] for d in documents]
        metadatas = [
            {k: v for k, v in d.items() if k not in ("id", "text")}
            for d in documents
        ]
        embeddings = embedder.encode(texts, show_progress_bar=False).tolist()

        self._collection.add(
            ids=ids,
            documents=texts,
            embeddings=embeddings,
            metadatas=metadatas,
        )

    def retrieve(self, query: str, top_k: Optional[int] = None) -> list[dict]:
        """
        Retrieve top-k relevant chunks for a query.
        Returns list of {text, score, metadata} dicts.
        """
        if not self._collection:
            raise RuntimeError("RAG system not initialized. Call initialize() first.")

        k = top_k or self.top_k
        embedder = self._get_embedder()
        query_embedding = embedder.encode([query], show_progress_bar=False).tolist()

        results = self._collection.query(
            query_embeddings=query_embedding,
            n_results=min(k, self._collection.count()),
            include=["documents", "metadatas", "distances"],
        )

        chunks = []
        for i, (doc, meta, dist) in enumerate(
            zip(
                results["documents"][0],
                results["metadatas"][0],
                results["distances"][0],
            )
        ):
            chunks.append({
                "text": doc,
                "score": 1 - dist,  # cosine similarity
                "metadata": meta,
            })

        return chunks

    def format_context(self, query: str, top_k: Optional[int] = None) -> str:
        """
        Retrieve and format chunks as a context string for LLM injection.
        Returns voice-optimized context (<150 words per chunk).
        """
        chunks = self.retrieve(query, top_k)
        if not chunks:
            return ""

        parts = ["Relevant information:"]
        for chunk in chunks:
            if chunk["score"] > 0.3:  # Only include reasonably relevant chunks
                parts.append(f"- {chunk['text']}")

        return "\n".join(parts) if len(parts) > 1 else ""

    def load_from_json(self, filepath: str):
        """Load additional knowledge from a JSON file."""
        with open(filepath) as f:
            docs = json.load(f)
        self.add_documents(docs)
        logger.info(f"Loaded {len(docs)} documents from {filepath}")


# ─── Global Instance ───────────────────────────────────────────────────────────

_rag_system: Optional[RAGSystem] = None


def get_rag_system() -> RAGSystem:
    global _rag_system
    if _rag_system is None:
        _rag_system = RAGSystem()
        _rag_system.initialize()
    return _rag_system
