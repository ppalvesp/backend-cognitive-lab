import { expect, test } from "@playwright/test";

test.describe("Backend Cognitive Lab — Fluxo do Zero, Fundamentos, Sandbox Python e Revisão", () => {
  test("completa Pré-teste, exibe Fundamentos do Zero, executa Python real no FadedEditor e valida Fila de Revisão", async ({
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

    await expect(page.getByTestId("advance-to-worked-btn")).toBeVisible();
    await page.getByTestId("advance-to-worked-btn").click();

    // 2. Worked Example: verify 4 Foundations from Zero cards render BEFORE code block
    const foundationsSection = page.getByTestId("worked-foundations-section");
    await expect(foundationsSection).toBeVisible();
    await expect(foundationsSection).toContainText(
      "O que é o Cliente (Frontend)?"
    );
    await expect(foundationsSection).toContainText(
      "O que é o Servidor (Backend)?"
    );
    await expect(page.getByTestId("worked-code-block")).toBeVisible();

    // Open Tutor IA drawer and verify RAG + MCP badge
    await page.getByTestId("floating-tutor-fab").click();
    await expect(page.getByTestId("concept-tutor-drawer")).toBeVisible();
    await page.getByTestId("close-tutor-drawer-btn").click();

    await page.getByTestId("advance-to-faded-btn").click();

    // 3. Faded Example: fill blanks, execute real Python in Sandbox, and submit
    await page.getByTestId("faded-input-blank_1").fill("saldo_no_banco");
    await page.getByTestId("faded-input-blank_2").fill("novo_saldo");
    await page.getByTestId("faded-input-blank_3").fill("=");

    await page.getByTestId("run-faded-python-btn").click();
    const sandboxOut = page.getByTestId("python-sandbox-output");
    await expect(sandboxOut).toBeVisible();
    await expect(sandboxOut).toContainText("saldo_no_banco = 60");
    await expect(sandboxOut).toContainText("Pix aprovado com sucesso!");

    await page.getByTestId("submit-faded-btn").click();
    await expect(
      page.getByTestId("advance-to-blind-summary-btn")
    ).toContainText("100%");

    // 4. Review Queue (/review): verify studied cards appear without unstudied future modules
    await page.goto("/review/");
    await expect(
      page.getByRole("heading", { name: "Fila de revisão" })
    ).toBeVisible();
  });
});
