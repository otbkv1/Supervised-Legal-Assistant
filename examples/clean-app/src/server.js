// Made-up demo server for testing Legal Pages Check.
import express from "express";
import { suggest } from "./suggest.js";
import { PORT } from "./config.js";

const app = express();
app.use(express.json());

app.post("/api/signup", (req, res) => {
  res.cookie("session", "demo", { httpOnly: true });
  res.json({ ok: true });
});
app.post("/api/lists/suggest", async (req, res) => res.json({ item: await suggest(req.body.list) }));
app.post("/api/account/delete", (req, res) => res.json({ deleted: true }));

app.listen(PORT);
