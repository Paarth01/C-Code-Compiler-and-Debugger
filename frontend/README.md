# Mini C IDE (front end)

React, Vite and Monaco front end for the compiler API in the repository root. The [main README](../README.md) covers the compiler itself.

```bash
# from the repository root, in one terminal
uvicorn api:app --reload        # API on http://127.0.0.1:8000

# from frontend/, in another
npm ci
npm run dev                     # http://localhost:5173
```

- **Compile / Run** call `POST /compile` and `POST /run`.
- **Debug** starts a session and steps, continues and syncs breakpoints over a WebSocket.
- **Check Code** calls `POST /debug/check`, two rule-based checks in [`heuristic_analyzer.py`](../heuristic_analyzer.py) (not AI).

The front end calls `http://127.0.0.1:8000` unless `VITE_API_BASE` is set. The API only accepts browser requests from the origins in `MINIC_CORS_ORIGINS` (default: `http://localhost:5173,http://127.0.0.1:5173`).
