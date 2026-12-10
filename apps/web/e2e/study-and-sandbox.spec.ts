import { expect, test } from "@playwright/test";

test.describe("Backend Cognitive Lab — Fluxo do Zero, Fundamentos, Sandboxes Python/SQL e Revisão", () => {
  test("completa Pré-teste, executa Python real com asserções e SQL em memória nos estágios de estudo", async ({
    page,
    request,
  }) => {
    // Reset local learner profile before starting E2E run so run is 100% deterministic
    await request.post("http://127.0.0.1:18080/api/v1/auth/me/reset");
    await request.patch("http://127.0.0.1:18080/api/v1/auth/me/onboarding", {
      data: { experience_level: "zero" },
    });

    await page.goto("/study/web-real-life/");

    // 1. Pretest Gate + Conceptual Anchor without spoiler
    await expect(
      page.getByTestId("request-anchor-btn-p0_web_q1")
    ).toBeVisible();
    await page.getByTestId("request-anchor-btn-p0_web_q1").click();
    await expect(page.getByTestId("anchor-card-p0_web_q1")).toContainText(
      "pizzaria"
    );

    await page.getByTestId("pretest-opt-p0_web_q1-b").click();
    await page.getByTestId("pretest-opt-p0_web_q2-b").click();
    await page.getByTestId("pretest-opt-p0_web_q3-b").click();
    await page.getByTestId("submit-pretest-btn").click();

    const synthesisCard = page.getByTestId("pretest-intuition-synthesis");
    await expect(synthesisCard).toBeVisible();
    await expect(synthesisCard).toContainText("O que você já intuía");
    await expect(synthesisCard).toContainText("O que é o Cliente (Frontend)?");

    await expect(page.getByTestId("advance-to-worked-btn")).toBeVisible();
    await page.getByTestId("advance-to-worked-btn").click();

    // 2. Worked Example: verify 4 Foundations from Zero cards + Tutor shortcut + Executar Exemplo
    const foundationsSection = page.getByTestId("worked-foundations-section");
    await expect(foundationsSection).toBeVisible();
    await expect(foundationsSection).toContainText(
      "O que é o Cliente (Frontend)?"
    );
    await expect(foundationsSection).toContainText(
      "O que é o Servidor (Backend)?"
    );
    await expect(page.getByTestId("worked-code-block")).toBeVisible();

    await page.getByTestId("ask-foundation-tutor-0").click();
    await expect(page.getByTestId("concept-tutor-drawer")).toBeVisible();
    await expect(page.getByTestId("tutor-chat-input")).toHaveValue(
      /O que é o Cliente \(Frontend\)\?/
    );
    await page.getByTestId("close-tutor-drawer-btn").click();

    await page.getByTestId("run-worked-sandbox-btn").click();
    await expect(page.getByTestId("worked-sandbox-output")).toContainText(
      "estoque_no_banco = 4"
    );

    await page.getByTestId("advance-to-faded-btn").click();

    // 3. Faded Example: test parenthesized equivalent expression + live assertions + equivalence credit
    await page.getByTestId("faded-input-blank_1").fill("(saldo_no_banco)");
    await page.getByTestId("faded-input-blank_2").fill("novo_saldo");
    await page.getByTestId("faded-input-blank_3").fill("=");

    await page.getByTestId("run-faded-python-btn").click();
    const sandboxOut = page.getByTestId("python-sandbox-output");
    await expect(sandboxOut).toBeVisible();
    await expect(sandboxOut).toContainText("saldo_no_banco = 60");
    await expect(page.getByTestId("sandbox-equivalence-badge")).toBeVisible();
    await expect(page.getByTestId("python-sandbox-assertions")).toContainText(
      "saldo_no_banco"
    );

    await page.getByTestId("submit-faded-btn").click();
    await expect(
      page.getByTestId("advance-to-blind-summary-btn")
    ).toContainText("100%");
    await expect(
      page.getByTestId("faded-equivalence-verified-msg")
    ).toBeVisible();

    // 4. Debug Challenge Python Sandbox reproduction
    await page.getByTestId("step-tab-debug_challenge").click();
    await page.getByTestId("run-debug-buggy-sandbox-btn").click();
    await expect(page.getByTestId("debug-buggy-sandbox-output")).toBeVisible();

    // 5. Phase 2.1 SQL Sandbox live execution (WorkedExample + DebugChallenge)
    await page.goto("/study/postgresql-fundamentals/");
    await page.getByTestId("pretest-opt-pg_q1-a").click();
    await page.getByTestId("pretest-opt-pg_q2-a").click();
    await page.getByTestId("pretest-opt-pg_q3-a").click();
    await page.getByTestId("submit-pretest-btn").click();
    await page.getByTestId("advance-to-worked-btn").click();

    await page.getByTestId("run-worked-sandbox-btn").click();
    await expect(page.getByTestId("worked-sandbox-output")).toContainText(
      "ana@loja.com"
    );

    await page.getByTestId("step-tab-debug_challenge").click();
    await page.getByTestId("run-debug-buggy-sandbox-btn").click();
    await expect(page.getByTestId("debug-buggy-sandbox-output")).toContainText(
      "3 linha(s) afetada(s)"
    );

    // 6. Doubts & Study Notebook Export + Review Queue (/review)
    await page.goto("/doubts/");
    await expect(page.getByTestId("export-notebook-pdf-btn")).toBeVisible();
    const downloadPromise = page.waitForEvent("download");
    await page.getByTestId("export-notebook-md-btn").click();
    const download = await downloadPromise;
    expect(download.suggestedFilename()).toContain("caderno-estudos-bcl");

    await page.goto("/review/");
    await expect(
      page.getByRole("heading", { name: "Fila de revisão" })
    ).toBeVisible();
  });
});
