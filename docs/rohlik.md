Co je MCP?
Model Context Protocol (MCP) je otevřený standard, který umožňuje AI asistentům bezpečně se připojit k externím datovým zdrojům a nástrojům. Připojením k MCP serveru Rohlíku můžete používat svého oblíbeného AI asistenta (ChatGPT, Claude, Claude Desktop atd.) k prohlížení produktů, správě košíku a nakupování na Rohlíku.



        "https://mcp.rohlik.cz/mcp",
        "--header",
        "rhl-email: ${RHL_EMAIL}",
        "--header",
        "rhl-pass: ${RHL_PASS}"
      ],
      "env":{
        "RHL_EMAIL":"email@gmail.com",
        "RHL_PASS":"vaseheslo"
