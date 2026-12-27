"""A small picture of how the agents work together, for each way of organising them."""
FLOWS = {
    "dynamic": ("The request decides the tasks, and a change brings a new plan", """
        R([Request]) --> P{{Plan made for it}}
        P --> A[Task] & B[Task]
        A & B --> C[Task that needs both] --> W([Answer])
        N[/Something changes/] -.-> P"""),
    "orchestrator": ("The orchestrator hands out tasks, reads reports and may plan again", """
        R([Request]) --> O{{Orchestrator}}
        O --> A[Agent] & B[Agent]
        A & B -- report --> O
        O --> W([Answer])"""),
    "sequential": ("Agents work one after another", """
        R([Request]) --> A[First agent] --> B[Next agent] --> W([Answer])"""),
    "parallel": ("Agents work at the same time and their reports are joined", """
        R([Request]) --> A[Agent 1] & B[Agent 2] & C[Agent 3]
        A & B & C --> J[Join reports] --> W([Answer])"""),
    "router": ("One decision picks the agents that are needed", """
        R([Request]) --> D{Which kind?}
        D -- chosen --> A[Agents for it] --> W([Answer])
        D -. not needed .-> B[Other agents]"""),
    "evaluator": ("A reviewer sends the draft back until it is accepted", """
        R([Request]) --> D[Drafter] --> V{Reviewer}
        V -- revise --> D
        V -- accepted --> W([Answer])"""),
    "hierarchical": ("A manager briefs team leads, who run their own agents", """
        R([Request]) --> M{{Manager}}
        M --> L1[Team lead] --> A[Agents]
        M --> L2[Team lead] --> B[Agents]
        A & B --> W([Answer])"""),
    "single": ("One agent uses every tool itself", """
        R([Request]) --> A[One agent]
        A <--> T[(Tools)]
        A --> W([Answer])"""),
}


def diagram(way: str) -> tuple[str, str]:
    """The Mermaid text and a sentence that says the same."""
    says, lines = FLOWS[way]
    return "graph TB" + lines, says
