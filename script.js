const panels = [...document.querySelectorAll("#loanForm .form-panel")];
const steps = [...document.querySelectorAll(".step")];
const message = document.getElementById("message");
const apiBaseUrl = String(window.LMS_CONFIG?.API_BASE_URL || "").replace(/\/+$/, "");
let currentStep = 0;
let scheduleRows = [];
let saving = false;

function apiFetch(path, options) {
  const isLocal = ["localhost", "127.0.0.1"].includes(window.location.hostname);
  if (!apiBaseUrl && !isLocal) {
    return Promise.reject(new Error("Set API_BASE_URL in config.js to your Render backend URL."));
  }
  return fetch(`${apiBaseUrl}${path}`, options);
}

function showMessage(text, type = "error") {
  message.textContent = text;
  message.className = `message show ${type}`;
}
function clearMessage() {
  message.textContent = "";
  message.className = "message";
}
function goToStep(index) {
  currentStep = index;
  panels.forEach((panel, i) => panel.classList.toggle("active", i === index));
  steps.forEach((step, i) => {
    step.classList.toggle("active", i === index);
    step.classList.toggle("done", i < index);
  });
  clearMessage();
  window.scrollTo({ top: 0, behavior: "smooth" });
}
const openingPage = document.getElementById("openingPage");
const loanAccountsPage = document.getElementById("loanAccountsPage");
const repaymentsPage = document.getElementById("repaymentsPage");
function showPage(page, menu) {
  [openingPage, loanAccountsPage, repaymentsPage].forEach(item => item.hidden = item !== page);
  document.querySelectorAll(".menu-item").forEach(item => item.classList.toggle("active", item === menu));
  const label = menu.textContent.trim();
  document.querySelector(".breadcrumb").innerHTML = `LMS <span>/</span> ${label}`;
  document.querySelector(".topbar h1").textContent = label === "Account Opening" ? "Open Loan Account" : label;
  window.scrollTo({ top: 0, behavior: "smooth" });
}
document.getElementById("menuOpening").addEventListener("click", () => showPage(openingPage, document.getElementById("menuOpening")));
document.getElementById("menuLoans").addEventListener("click", () => showPage(loanAccountsPage, document.getElementById("menuLoans")));
document.getElementById("menuRepayments").addEventListener("click", () => showPage(repaymentsPage, document.getElementById("menuRepayments")));

document.getElementById("cif").addEventListener("input", e => {
  e.target.value = e.target.value.replace(/\D/g, "").slice(0, 8);
});
document.getElementById("loanAmount").addEventListener("input", e => {
  updateProcessingFee();
  updateMaturityDate();
});
document.getElementById("repaymentAccount").addEventListener("input", e => e.target.value = e.target.value.replace(/\D/g, "").slice(0, 12));
document.getElementById("product").addEventListener("change", e => {
  document.getElementById("productCode").value = ({ "Personal Loan": "001", "Home Loan": "002", "Education Loan": "003" })[e.target.value] || "";
});
document.getElementById("collateral").addEventListener("change", e => {
  document.getElementById("fileName").textContent =
    e.target.files[0] ? e.target.files[0].name : "PDF, JPG or PNG (prototype attachment field)";
});
document.getElementById("installmentsEnabled").addEventListener("change", e => {
  document.getElementById("installments").disabled = !e.target.checked;
  if (!e.target.checked) document.getElementById("maturityDate").value = "";
  else updateMaturityDate();
});
function updateProcessingFee() {
  const amount = Number(document.getElementById("loanAmount").value);
  const fee = Number.isFinite(amount) && amount > 0 ? Math.round(amount * 2) / 100 : 0;
  document.getElementById("processingFee").value = fee.toFixed(2);
  document.getElementById("netDisbursement").textContent = amount > 0 ? `Net disbursement: ${money(amount - fee)}` : "Enter the loan amount to calculate the fee.";
}
document.getElementById("installments").addEventListener("input", updateMaturityDate);
document.getElementById("frequency").addEventListener("change", updateMaturityDate);
document.getElementById("firstDueDate").addEventListener("change", updateMaturityDate);

function periodsPerYear() {
  return { monthly: 12, quarterly: 4, halfyearly: 2, annually: 1 }[document.getElementById("frequency").value];
}
function addPeriods(date, frequency, count) {
  const d = new Date(date + "T12:00:00");
  const months = { monthly: 1, quarterly: 3, halfyearly: 6, annually: 12 }[frequency] * count;
  const originalDay = d.getDate();
  d.setDate(1);
  d.setMonth(d.getMonth() + months);
  const lastDay = new Date(d.getFullYear(), d.getMonth() + 1, 0).getDate();
  d.setDate(Math.min(originalDay, lastDay));
  return d;
}
function formatDate(date) {
  return date.toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });
}
function updateMaturityDate() {
  const firstDate = document.getElementById("firstDueDate").value;
  const count = Number(document.getElementById("installments").value);
  if (!document.getElementById("installmentsEnabled").checked || !firstDate || !count || count < 1) {
    document.getElementById("maturityDate").value = "";
    return;
  }
  const frequency = document.getElementById("frequency").value;
  const maturity = addPeriods(firstDate, frequency, count - 1);
  document.getElementById("maturityDate").value =
    `${maturity.getFullYear()}-${String(maturity.getMonth()+1).padStart(2,"0")}-${String(maturity.getDate()).padStart(2,"0")}`;
}

document.getElementById("submitAccount").addEventListener("click", () => {
  const cif = document.getElementById("cif").value.trim();
  const product = document.getElementById("product").value;
  if (!/^\d{8}$/.test(cif)) return showMessage("Enter a valid 8-digit CIF number.");
  if (!product) return showMessage("Select a loan product.");
  goToStep(1);
});
document.getElementById("toInterest").addEventListener("click", () => {
  const amount = Number(document.getElementById("loanAmount").value);
  const account = document.getElementById("repaymentAccount").value.trim();
  if (!Number.isFinite(amount) || amount <= 0) return showMessage("Enter a valid loan amount greater than zero.");
  if (!/^\d{12}$/.test(account)) return showMessage("Repayment account number must contain exactly 12 digits.");
  if (!document.getElementById("repaymentMethod").value) return showMessage("Select ECS or NACH as the repayment method.");
  goToStep(2);
});
document.getElementById("generateSchedule").addEventListener("click", () => {
  const rate = Number(document.getElementById("interestRate").value);
  const count = Number(document.getElementById("installments").value);
  const firstDate = document.getElementById("firstDueDate").value;
  const amount = Number(document.getElementById("loanAmount").value);
  if (!Number.isFinite(rate) || rate < 10 || rate > 12) return showMessage("Interest rate must be between 10% and 12%.");
  if (!document.getElementById("installmentsEnabled").checked) return showMessage("Select the installment count option before generating the schedule.");
  if (!Number.isInteger(count) || count < 1 || count > 600) return showMessage("Enter a whole number of installments between 1 and 600.");
  if (!firstDate) return showMessage("Select the first installment date.");
  if (!Number.isFinite(amount) || amount <= 0) return showMessage("Enter a valid loan amount first.");
  if (!document.getElementById("repaymentMethod").value) return showMessage("Select ECS or NACH as the repayment method.");
  createSchedule(amount, rate, count, firstDate);
  goToStep(3);
});
document.querySelectorAll("[data-back]").forEach(btn => btn.addEventListener("click", () => goToStep(Math.max(0, currentStep - 1))));
steps.forEach(step => step.addEventListener("click", () => {
  const target = Number(step.dataset.step);
  if (target <= currentStep) goToStep(target);
  else showMessage("Complete the current step before moving forward.");
}));

function money(value) {
  return new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 2 }).format(value);
}
function createSchedule(principal, annualRate, count, firstDate) {
  const frequency = document.getElementById("frequency").value;
  const periods = periodsPerYear();
  const periodicRate = annualRate / 100 / periods;
  const emi = periodicRate === 0 ? principal / count :
    principal * periodicRate * Math.pow(1 + periodicRate, count) /
    (Math.pow(1 + periodicRate, count) - 1);
  let balance = principal;
  let totalPrincipal = 0, totalInterest = 0;
  scheduleRows = [];

  for (let i = 1; i <= count; i++) {
    const interest = balance * periodicRate;
    let principalPart = emi - interest;
    let installment = emi;
    if (i === count || principalPart > balance) {
      principalPart = balance;
      installment = principalPart + interest;
    }
    balance = Math.max(0, balance - principalPart);
    totalPrincipal += principalPart;
    totalInterest += interest;
    scheduleRows.push({
      installment: i,
      dueDate: formatDate(addPeriods(firstDate, frequency, i - 1)),
      principal: principalPart,
      interest,
      emi: installment,
      balance
    });
  }
  document.getElementById("summaryLoan").textContent = money(principal);
  document.getElementById("summaryRate").textContent = `${annualRate.toFixed(2)}%`;
  document.getElementById("summaryCount").textContent = count;
  document.getElementById("summaryEmi").textContent = money(emi);
  document.getElementById("scheduleBody").innerHTML = scheduleRows.map(row => `
    <tr>
      <td>${row.installment}</td>
      <td>${row.dueDate}</td>
      <td>${money(row.principal)}</td>
      <td>${money(row.interest)}</td>
      <td><strong>${money(row.emi)}</strong></td>
      <td>${money(row.balance)}</td>
    </tr>`).join("");
  document.getElementById("scheduleTotals").textContent =
    `Total principal: ${money(totalPrincipal)}  •  Total interest: ${money(totalInterest)}  •  Total payable: ${money(totalPrincipal + totalInterest)}`;
}
document.getElementById("downloadCsv").addEventListener("click", () => {
  if (!scheduleRows.length) return showMessage("Generate the repayment schedule before exporting.");
  const headers = ["Installment", "Due Date", "Principal", "Interest", "EMI", "Outstanding Balance"];
  const rows = scheduleRows.map(r => [r.installment, r.dueDate, r.principal.toFixed(2), r.interest.toFixed(2), r.emi.toFixed(2), r.balance.toFixed(2)]);
  const csv = [headers, ...rows].map(row => row.join(",")).join("\n");
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = "loan-repayment-schedule.csv"; a.click();
  URL.revokeObjectURL(url);
});
document.getElementById("saveLoan").addEventListener("click", async () => {
  if (saving) return;
  if (!scheduleRows.length) return showMessage("Generate the repayment schedule before saving.");
  const file = document.getElementById("collateral").files[0];
  const frequency = document.getElementById("frequency").value;
  const firstDate = document.getElementById("firstDueDate").value;
  const payload = {
    cif: document.getElementById("cif").value.trim(),
    product: document.getElementById("product").value,
    productCode: document.getElementById("productCode").value,
    loanAmount: Number(document.getElementById("loanAmount").value),
    maturityDate: document.getElementById("maturityDate").value || null,
    repaymentAccount: document.getElementById("repaymentAccount").value.trim(),
    collateral: file ? { name: file.name, type: file.type, size: file.size } : null,
    interestRate: Number(document.getElementById("interestRate").value),
    interestType: document.querySelector('input[name="interestType"]:checked').value,
    frequency,
    installments: Number(document.getElementById("installments").value),
    repaymentMethod: document.getElementById("repaymentMethod").value,
    processingFee: Number(document.getElementById("processingFee").value || 0),
    firstDueDate: firstDate,
    schedule: scheduleRows.map(row => {
      const date = addPeriods(firstDate, frequency, row.installment - 1);
      return { ...row, dueDate: `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}` };
    })
  };
  const button = document.getElementById("saveLoan");
  saving = true;
  button.disabled = true;
  button.textContent = "Saving…";
  try {
    const response = await apiFetch("/api/loans", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload)
    });
    const responseText = await response.text();
    let result;
    try {
      result = JSON.parse(responseText);
    } catch {
      throw new Error(`The server at ${window.location.origin} returned a web page instead of API JSON. Start server.py and open http://127.0.0.1:8000 (do not open index.html directly or use Live Server).`);
    }
    if (!response.ok) throw new Error(result.error || "Could not save loan application.");
    showMessage(`Loan application saved. Reference: ${result.id}; loan account: ${result.loanAccountNumber}; net disbursement: ${money(result.disbursedAmount)}.`, "success");
  } catch (error) {
    showMessage(`${error.message} Make sure the LMS API server is running.`);
  } finally {
    saving = false;
    button.disabled = false;
    button.textContent = "Save Loan Application";
  }
});

async function fetchLoanAccount(accountNumber) {
  if (!/^\d{12}$/.test(accountNumber)) throw new Error("Enter a 12-digit loan account number.");
  const response = await apiFetch(`/api/loan-accounts/${accountNumber}`);
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "Could not find loan account.");
  return result;
}
function renderLoanAccount(loan, target) {
  target.innerHTML = `<div class="account-summary"><strong>${loan.product} · ${loan.loan_account_number}</strong><span>Loan amount: ${money(loan.loan_amount)}</span><span>Net disbursement: ${money(loan.disbursed_amount)}</span><span>Outstanding balance: ${money(loan.outstanding_balance)}</span><span>Repayment account: ${loan.repayment_account}</span></div>`;
}
document.getElementById("lookupLoanButton").addEventListener("click", async () => {
  const message = document.getElementById("loanLookupMessage");
  const result = document.getElementById("loanAccountResult");
  message.className = "message";
  result.textContent = "";
  try {
    const loan = await fetchLoanAccount(document.getElementById("lookupLoanAccount").value.trim());
    renderLoanAccount(loan, result);
  } catch (error) {
    message.textContent = error.message;
    message.className = "message show error";
  }
});

const repaymentLoanNumber = document.getElementById("repaymentLoanNumber");
const repaymentAmount = document.getElementById("repaymentAmount");
const repaymentPayTo = document.getElementById("repaymentPayTo");
let repaymentLoan = null;
let casaBalanceValue = 0;
for (const inputId of ["lookupLoanAccount", "repaymentLoanNumber"]) {
  document.getElementById(inputId).addEventListener("input", e => e.target.value = e.target.value.replace(/\D/g, "").slice(0, 12));
}
async function loadRepaymentLoan() {
  const target = document.getElementById("repaymentAccountResult");
  repaymentLoan = null;
  repaymentPayTo.value = "";
  target.textContent = "";
  if (!/^\d{12}$/.test(repaymentLoanNumber.value)) return;
  try {
    repaymentLoan = await fetchLoanAccount(repaymentLoanNumber.value);
    renderLoanAccount(repaymentLoan, target);
    if (document.getElementById("repaymentType").value === "foreclosure") repaymentAmount.value = repaymentLoan.outstanding_balance.toFixed(2);
    updatePaymentDestination();
  } catch (error) {
    target.textContent = error.message;
  }
}
function updatePaymentDestination() {
  const amount = Number(repaymentAmount.value);
  const account = repaymentLoanNumber.value.trim();
  repaymentPayTo.value = amount > 0 && account ? `${money(amount)} → ${account}` : "";
}
repaymentLoanNumber.addEventListener("change", loadRepaymentLoan);
repaymentLoanNumber.addEventListener("blur", loadRepaymentLoan);
repaymentAmount.addEventListener("input", updatePaymentDestination);
document.getElementById("repaymentType").addEventListener("change", () => {
  if (repaymentLoan && document.getElementById("repaymentType").value === "foreclosure") {
    repaymentAmount.value = Number(repaymentLoan.outstanding_balance).toFixed(2);
    updatePaymentDestination();
  }
});
document.getElementById("submitRepayment").addEventListener("click", async () => {
  const message = document.getElementById("repaymentMessage");
  message.className = "message";
  const type = document.getElementById("repaymentType").value;
  const amount = Number(repaymentAmount.value);
  const accountNumber = repaymentLoanNumber.value.trim();
  if (!type) { message.textContent = "Select a repayment type."; message.className = "message show error"; return; }
  if (!/^\d{12}$/.test(accountNumber)) { message.textContent = "Enter a 12-digit loan account number."; message.className = "message show error"; return; }
  if (!Number.isFinite(amount) || amount <= 0) { message.textContent = "Enter a payment amount greater than zero."; message.className = "message show error"; return; }
  try {
    const response = await apiFetch("/api/repayments", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ type, loanAccountNumber: accountNumber, amount })
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Could not apply payment.");
    casaBalanceValue = result.casaBalance;
    document.getElementById("casaBalance").value = money(casaBalanceValue);
    repaymentAmount.value = "";
    repaymentPayTo.value = "";
    await loadRepaymentLoan();
    message.textContent = `${result.message} ${money(result.amountPaid)} paid to loan account ${result.loanAccountNumber}. New outstanding: ${money(result.outstandingBalance)}.`;
    message.className = "message show success";
  } catch (error) {
    message.textContent = error.message;
    message.className = "message show error";
  }
});

apiFetch("/api/casa-account").then(response => response.json()).then(account => {
  document.getElementById("casaAccountNumber").value = account.account_number;
  casaBalanceValue = Number(account.balance);
  document.getElementById("casaBalance").value = money(casaBalanceValue);
}).catch(() => {
  document.getElementById("casaAccountNumber").value = "API unavailable";
});

// Default first due date to one month from today.
const defaultDue = new Date();
defaultDue.setMonth(defaultDue.getMonth() + 1);
document.getElementById("firstDueDate").value =
  `${defaultDue.getFullYear()}-${String(defaultDue.getMonth()+1).padStart(2,"0")}-${String(defaultDue.getDate()).padStart(2,"0")}`;
updateMaturityDate();
updateProcessingFee();
