// Made-up demo server for testing Legal Pages Check.
import express from "express";
import { summarize } from "./summary.js";
import { PORT } from "./config.js";

const app = express();
app.use(express.json());

app.post("/api/signup", (req, res) => res.json({ ok: true }));
app.post("/api/notes", async (req, res) => res.json({ summary: await summarize(req.body.text) }));
app.get("/api/notes", (req, res) => res.json([]));

app.listen(PORT);
