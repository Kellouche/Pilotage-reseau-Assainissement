/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-12-11
 * Date de modification : 2026-12-11
 * Objet : Hook Claude Code (PostToolUse Edit/Write) — node --check sur les
 *         fichiers static/**.js modifiés (bloquant) et rappel de la limite
 *         de 600 lignes (docs/CONVENTIONS_CODE.md §2).
 * ================================================================================
 */

import { execFileSync } from "node:child_process";
import { readFileSync, existsSync } from "node:fs";
import path from "node:path";

const LIMITE_LIGNES = 600;
const EXTENSIONS_SOURCE = new Set([".py", ".js", ".html", ".css"]);

function lireEntree() {
  try {
    return JSON.parse(readFileSync(0, "utf8") || "{}");
  } catch {
    return {};
  }
}

const entree = lireEntree();
const fichier = entree?.tool_input?.file_path;
if (!fichier || !existsSync(fichier)) process.exit(0);

const racine = process.env.CLAUDE_PROJECT_DIR || entree.cwd || process.cwd();
const relatif = path.relative(racine, fichier).split(path.sep).join("/");
const extension = path.extname(fichier).toLowerCase();

// 1. Syntaxe JavaScript du frontend (équivalent du job CI js-syntax) : bloquant.
if (extension === ".js" && relatif.startsWith("static/")) {
  try {
    execFileSync("node", ["--check", fichier], { stdio: "pipe" });
  } catch (erreur) {
    const detail = (erreur.stderr || erreur.message || "").toString().trim();
    process.stderr.write(`node --check a échoué sur ${relatif} :\n${detail}\n`);
    process.exit(2);
  }
}

// 2. Limite de taille : simple rappel transmis à Claude, non bloquant.
if (EXTENSIONS_SOURCE.has(extension) && !relatif.startsWith("docs/_archive")) {
  const lignes = readFileSync(fichier, "utf8").replace(/\n$/, "").split("\n").length;
  if (lignes > LIMITE_LIGNES) {
    const message =
      `${relatif} fait ${lignes} lignes (> ${LIMITE_LIGNES}). ` +
      "Ne pas le faire grossir : découper en modules (CONVENTIONS_CODE §2, P2-24).";
    process.stdout.write(
      JSON.stringify({
        hookSpecificOutput: { hookEventName: "PostToolUse", additionalContext: message },
      }),
    );
  }
}

process.exit(0);
