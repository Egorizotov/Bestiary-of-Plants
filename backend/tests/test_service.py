from pathlib import Path

from backend.app.config import Settings
from backend.app.corpus import load_corpus
from backend.app.service import PlantKnowledgeService


PROJECT = Path(__file__).resolve().parents[2]


def make_settings(**kwargs):
    base = Settings(data_file=PROJECT / "data" / "plants.jsonl")
    values = base.__dict__ | kwargs
    return Settings(**values)


def test_seed_corpus_loads_unique_documents():
    docs = load_corpus(PROJECT / "data" / "plants.jsonl")
    assert len(docs) >= 30
    assert len({doc.document_id for doc in docs}) == len(docs)


def test_search_finds_plant_by_name_and_alias():
    service = PlantKnowledgeService(make_settings())
    assert service.search("Dionaea muscipula", 5)[0]["document_id"] == "D05"
    assert service.search("кувшиночник", 5)[0]["document_id"] in {"D10", "D11", "D12"}


def test_ask_returns_retrieval_only_when_llm_is_not_configured():
    service = PlantKnowledgeService(make_settings(llm_provider="none"))
    result = service.ask("венерина мухоловка ловушка створки")
    assert result["status"] == "answered"
    assert result["generation_mode"] == "retrieval_only"
    assert result["sources"]
    assert "без генеративного пересказа" in result["answer"]


def test_ask_abstains_on_question_outside_corpus():
    service = PlantKnowledgeService(make_settings(llm_provider="none"))
    result = service.ask("Когда проводят пересадку орхидеи Phalaenopsis после цветения?")
    assert result["status"] == "insufficient_data"
    assert result["sources"] == []


class FakeLLM:
    def __init__(self):
        self.calls = 0

    def chat(self, messages, tools=None):
        self.calls += 1
        if self.calls == 1:
            assert tools
            return {"tool_calls": [{
                "id": "call-1",
                "type": "function",
                "function": {"name": "search_plant_knowledge", "arguments": '{"query":"непентес кувшин"}'},
            }]}
        tool_message = next(m for m in reversed(messages) if m["role"] == "tool")
        assert "source_ref" in tool_message["content"]
        return {"content": "Непентес образует кувшинчатые ловушки [S2]."}


def test_agent_can_call_search_tool_and_receives_source_refs():
    settings = make_settings(llm_provider="ollama", agent_max_tool_calls=2)
    service = PlantKnowledgeService(settings)
    fake = FakeLLM()
    service.llm = fake
    result = service.ask("Что известно о хищных ловушках растений?", agentic=True)
    assert result["generation_mode"] == "agentic_rag"
    assert result["retrieval"]["tool_calls"] == 1
    assert "[S2]" in result["answer"]
    assert len(result["sources"]) >= 1


class BudgetLLM:
    def __init__(self):
        self.calls = 0

    def chat(self, messages, tools=None):
        self.calls += 1
        if self.calls == 1:
            assert tools is not None
            return {"tool_calls": [{
                "id": "budget-call-1",
                "type": "function",
                "function": {"name": "search_plant_knowledge", "arguments": '{"query":"непентес кувшин"}'},
            }]}
        assert tools is None, "tools must be removed after reaching the call budget"
        return {"content": "В имеющихся материалах описаны кувшинчатые ловушки непентеса [S1]."}


def test_agent_removes_tools_after_call_budget_is_reached():
    service = PlantKnowledgeService(make_settings(llm_provider="ollama", agent_max_tool_calls=1))
    fake = BudgetLLM()
    service.llm = fake
    result = service.ask("Опиши хищные ловушки растений", agentic=True)
    assert fake.calls == 2
    assert result["retrieval"]["tool_calls"] == 1
    assert result["generation_mode"] == "agentic_rag"


class PersistentToolLLM:
    """Simulates a model that ignores the server's disabled-tools signal."""
    def __init__(self):
        self.calls = 0

    def chat(self, messages, tools=None):
        self.calls += 1
        if self.calls == 1:
            assert tools is not None
        else:
            assert tools is None
        return {"tool_calls": [{
            "id": f"ignored-tools-{self.calls}",
            "type": "function",
            "function": {"name": "search_plant_knowledge", "arguments": '{"query":"непентес кувшин"}'},
        }]}

def test_agent_stops_if_model_requests_tools_after_budget_is_exhausted():
    service = PlantKnowledgeService(make_settings(llm_provider="ollama", agent_max_tool_calls=1))
    fake = PersistentToolLLM()
    service.llm = fake
    result = service.ask("Расскажи о венериной мухоловке", agentic=True)
    assert fake.calls == 2
    assert result["generation_mode"] == "retrieval_only"
    assert result["retrieval"]["tool_calls"] == 1
    assert result["sources"]


def test_llm_can_be_disabled_per_request_even_when_provider_is_configured():
    settings = make_settings(llm_provider="ollama")
    service = PlantKnowledgeService(settings)
    fake = BudgetLLM()
    service.llm = fake
    result = service.ask("Что такое росянка?", use_llm=False)
    assert result["generation_mode"] == "retrieval_only"
    assert result["sources"]
    assert fake.calls == 0


class HistoryAwareLLM:
    def __init__(self):
        self.messages = None

    def chat(self, messages, tools=None):
        self.messages = messages
        assert tools is None
        return {"content": "По предыдущему контексту и найденным материалам: сведения приведены [S1]."}


def test_conversation_history_is_context_but_current_sources_remain_fresh():
    service = PlantKnowledgeService(make_settings(llm_provider="ollama", agentic_enabled=False))
    fake = HistoryAwareLLM()
    service.llm = fake
    history = [
        {"role": "user", "content": "Расскажи о венериной мухоловке"},
        {"role": "assistant", "content": "Это хищное растение."},
    ]
    result = service.ask("А как она ловит добычу?", conversation_history=history)
    assert result["generation_mode"] == "rag"
    assert fake.messages[1:3] == history
    assert "Вопрос пользователя" in fake.messages[-1]["content"]


# Regression: an old topic must not become evidence for a different question.
FLYTRAP_HISTORY = [
    {"role": "user", "content": "Как венерина мухоловка захватывает добычу?"},
    {"role": "assistant", "content": "Ловушка захлопывается [S1]."},
]


def test_topic_switch_outside_corpus_abstains_in_existing_chat():
    service = PlantKnowledgeService(make_settings(llm_provider="none"))
    result = service.ask("Как пересаживать Phalaenopsis?", conversation_history=FLYTRAP_HISTORY)
    assert result["status"] == "insufficient_data"
    assert result["sources"] == []


def test_new_topic_within_corpus_does_not_inherit_history():
    service = PlantKnowledgeService(make_settings(llm_provider="ollama", agentic_enabled=False))
    fake = HistoryAwareLLM()
    service.llm = fake
    query = "Как поливать непентес?"
    result = service.ask(query, conversation_history=FLYTRAP_HISTORY)
    assert result["generation_mode"] == "rag"
    assert len(fake.messages) == 2  # system + current question and retrieved evidence
    assert result["sources"][0]["scientific_name"] == "Nepenthes"
    assert [s["document_id"] for s in result["sources"]] == [s["document_id"] for s in service.ask(query, use_llm=False)["sources"]]


def test_explicit_follow_up_preserves_previous_topic_with_current_hits():
    service = PlantKnowledgeService(make_settings(llm_provider="none"))
    result = service.ask("А какой у неё ареал?", conversation_history=FLYTRAP_HISTORY)
    assert result["status"] == "answered"
    assert result["sources"][0]["document_id"] == "D06"
    assert all(s["scientific_name"] == "Dionaea muscipula" for s in result["sources"])


def test_follow_up_without_current_evidence_abstains():
    service = PlantKnowledgeService(make_settings(llm_provider="none"))
    result = service.ask("А когда она цветёт?", conversation_history=FLYTRAP_HISTORY)
    assert result["status"] == "insufficient_data"
    assert result["sources"] == []


def test_explicit_unknown_latin_name_is_not_treated_as_anaphora():
    service = PlantKnowledgeService(make_settings(llm_provider="none"))
    result = service.ask("А как её пересаживать, Phalaenopsis?", conversation_history=FLYTRAP_HISTORY)
    assert result["status"] == "insufficient_data"
    assert result["sources"] == []


class NoContextAgent:
    def chat(self, messages, tools=None):
        assert len(messages) == 2  # no previous topic even in agent mode
        assert "мухоловк" not in messages[-1]["content"]
        assert tools
        return {"content": "В корпусе нет сведений."}


def test_agent_does_not_receive_previous_topic_on_standalone_miss():
    service = PlantKnowledgeService(make_settings(llm_provider="ollama", agentic_enabled=True))
    service.llm = NoContextAgent()
    result = service.ask("Как пересаживать Phalaenopsis?", conversation_history=FLYTRAP_HISTORY)
    assert result["status"] == "insufficient_data"
    assert result["sources"] == []


def test_follow_up_without_resolved_previous_topic_abstains():
    service = PlantKnowledgeService(make_settings(llm_provider="none"))
    history = FLYTRAP_HISTORY + [
        {"role": "user", "content": "Как пересаживать Phalaenopsis?"},
        {"role": "assistant", "content": "Недостаточно данных."},
    ]
    result = service.ask("А какой у неё ареал?", conversation_history=history)
    assert result["status"] == "insufficient_data"
    assert result["sources"] == []


def test_consecutive_follow_ups_keep_most_recent_standalone_topic():
    service = PlantKnowledgeService(make_settings(llm_provider="none"))
    history = FLYTRAP_HISTORY + [
        {"role": "user", "content": "А как она ловит добычу?"},
        {"role": "assistant", "content": "Ловушка захлопывается."},
    ]
    result = service.ask("А какой у неё ареал?", conversation_history=history)
    assert result["sources"][0]["scientific_name"] == "Dionaea muscipula"


def test_invalid_generated_source_ref_falls_back_to_real_sources():
    service = PlantKnowledgeService(make_settings(llm_provider="ollama", agentic_enabled=False))
    class InvalidSourceLLM:
        def chat(self, messages, tools=None):
            return {"content": "Непроверенный ответ [S999]."}
    service.llm = InvalidSourceLLM()
    result = service.ask("Что такое венерина мухоловка?")
    assert result["generation_mode"] == "retrieval_only"
    assert "S999" not in result["answer"]
    assert "неизвестный источник" in result["warning"]
    assert result["sources"]


def test_intentionally_disabled_llm_has_accurate_status_text():
    service = PlantKnowledgeService(make_settings(llm_provider="ollama"))
    result = service.ask("Что такое росянка?", use_llm=False)
    assert "генерация отключена" in result["answer"]
    assert "недоступна" not in result["answer"]
