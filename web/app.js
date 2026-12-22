"use strict";

const TOKEN_KEY = "qb_session_token";
const CUSTOMER_NAME_KEY = "qb_customer_name";

const loginView = document.getElementById("login-view");
const chatView = document.getElementById("chat-view");
const loginForm = document.getElementById("login-form");
const customerIdInput = document.getElementById("customer-id");
const last4Input = document.getElementById("last4");
const loginButton = document.getElementById("login-button");
const loginError = document.getElementById("login-error");
const sessionLabel = document.getElementById("session-label");
const conversation = document.getElementById("conversation");
const messageForm = document.getElementById("message-form");
const messageInput = document.getElementById("message-input");
const sendButton = document.getElementById("send-button");
const typingIndicator = document.getElementById("typing-indicator");
const ticketsButton = document.getElementById("tickets-button");
const closeTicketsButton = document.getElementById("close-tickets-button");
const ticketsPanel = document.getElementById("tickets-panel");
const ticketsStatus = document.getElementById("tickets-status");
const ticketsList = document.getElementById("tickets-list");
const newChatButton = document.getElementById("new-chat-button");
const logoutButton = document.getElementById("logout-button");
const talkButton = document.getElementById("talk-button");

let sessionToken = sessionStorage.getItem(TOKEN_KEY) || "";
let customerName = sessionStorage.getItem(CUSTOMER_NAME_KEY) || "";
let currentChatId = createChatId();
let isSending = false;

function createChatId() {
  if (window.crypto && typeof window.crypto.randomUUID === "function") {
    return `chat-${window.crypto.randomUUID()}`;
  }
  return `chat-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function showLogin(message) {
  chatView.hidden = true;
  loginView.hidden = false;
  loginError.textContent = message || "";
  loginButton.disabled = false;
  customerIdInput.focus();
}

function showChat() {
  loginView.hidden = true;
  chatView.hidden = false;
  loginError.textContent = "";
  if (customerName) {
    sessionLabel.textContent = `Signed in as ${customerName}`;
    sessionLabel.hidden = false;
  } else {
    sessionLabel.hidden = true;
  }
  messageInput.focus();
}

function setComposerBusy(busy) {
  isSending = busy;
  sendButton.disabled = busy;
  talkButton.disabled = busy;
  newChatButton.disabled = busy;
  messageForm.setAttribute("aria-busy", busy ? "true" : "false");
  typingIndicator.hidden = !busy;
}

function scrollConversation() {
  conversation.scrollTop = conversation.scrollHeight;
}

function addMessage(role, text, sources, ticket) {
  const wrapper = document.createElement("article");
  wrapper.className = `message ${role}`;

  const bubble = document.createElement("p");
  bubble.className = "bubble";
  bubble.setAttribute("dir", "auto");
  bubble.textContent = text;
  wrapper.appendChild(bubble);

  if (Array.isArray(sources) && sources.length > 0) {
    const sourceBox = document.createElement("div");
    sourceBox.className = "sources";

    const sourceTitle = document.createElement("p");
    sourceTitle.className = "sources-title";
    sourceTitle.textContent = "Sources";
    sourceBox.appendChild(sourceTitle);

    const list = document.createElement("ul");
    for (const source of sources) {
      const item = document.createElement("li");
      item.setAttribute("dir", "auto");
      item.textContent = String(source);
      list.appendChild(item);
    }
    sourceBox.appendChild(list);
    wrapper.appendChild(sourceBox);
  }

  if (ticket && ticket.ticket_id) {
    const ticketBox = document.createElement("div");
    ticketBox.className = "ticket-info";
    ticketBox.setAttribute("dir", "auto");
    ticketBox.textContent = `Ticket ${ticket.ticket_id} · ${ticket.status || "open"}`;
    wrapper.appendChild(ticketBox);
  }

  conversation.appendChild(wrapper);
  scrollConversation();
}

function addNotice(text, kind) {
  addMessage(kind || "system", text, [], null);
}

function clearConversation() {
  conversation.replaceChildren();
}

function clearSession() {
  sessionToken = "";
  customerName = "";
  currentChatId = createChatId();
  sessionStorage.removeItem(TOKEN_KEY);
  sessionStorage.removeItem(CUSTOMER_NAME_KEY);
  sessionLabel.hidden = true;
  sessionLabel.textContent = "";
  clearConversation();
  closeTickets();
  setComposerBusy(false);
  messageInput.value = "";
}

function handleSessionExpired() {
  clearSession();
  showLogin("Your session has ended. Please log in again.");
}

async function apiRequest(path, options) {
  const requestOptions = options || {};
  const headers = new Headers(requestOptions.headers || {});
  if (requestOptions.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (sessionToken && path !== "/api/login") {
    headers.set("Authorization", `Bearer ${sessionToken}`);
  }

  let response;
  try {
    response = await fetch(path, {
      ...requestOptions,
      headers,
      credentials: "same-origin"
    });
  } catch (error) {
    throw new Error(
      "We could not reach the server. Please check your connection and try again."
    );
  }

  let data = {};
  try {
    data = await response.json();
  } catch (error) {
    data = {};
  }

  if (response.status === 401 && path !== "/api/login") {
    handleSessionExpired();
    const expired = new Error("Your session has ended. Please log in again.");
    expired.sessionExpired = true;
    throw expired;
  }

  if (!response.ok) {
    const detail =
      typeof data.detail === "string"
        ? data.detail
        : "Something went wrong. Please try again.";
    throw new Error(detail);
  }

  return data;
}

async function login(event) {
  event.preventDefault();
  const customerId = customerIdInput.value.trim();
  const last4 = last4Input.value.trim();
  loginError.textContent = "";

  if (!customerId || !last4) {
    loginError.textContent =
      "Enter your customer ID and the last 4 phone digits.";
    return;
  }

  loginButton.disabled = true;
  try {
    const data = await apiRequest("/api/login", {
      method: "POST",
      body: JSON.stringify({ customer_id: customerId, last4: last4 })
    });
    sessionToken = String(data.token || "");
    customerName = String(data.name || "");
    sessionStorage.setItem(TOKEN_KEY, sessionToken);
    sessionStorage.setItem(CUSTOMER_NAME_KEY, customerName);
    currentChatId = createChatId();
    clearConversation();
    last4Input.value = "";
    customerIdInput.value = "";
    showChat();
  } catch (error) {
    loginError.textContent = error.message;
  } finally {
    loginButton.disabled = false;
  }
}

async function sendMessage(text) {
  const message = String(text || "").trim();
  if (!message || isSending) {
    return;
  }

  addMessage("customer", message, [], null);
  messageInput.value = "";
  setComposerBusy(true);

  try {
    const data = await apiRequest("/api/chat", {
      method: "POST",
      body: JSON.stringify({ chat_id: currentChatId, message: message })
    });
    addMessage(
      "assistant",
      String(data.reply || ""),
      Array.isArray(data.sources) ? data.sources : [],
      data.ticket || null
    );
  } catch (error) {
    if (!error.sessionExpired) {
      addNotice(error.message, "error");
    }
  } finally {
    setComposerBusy(false);
    messageInput.focus();
  }
}

function renderTickets(tickets) {
  ticketsList.replaceChildren();
  if (!Array.isArray(tickets) || tickets.length === 0) {
    ticketsStatus.textContent = "No tickets yet.";
    return;
  }

  ticketsStatus.textContent = "";
  for (const ticket of tickets) {
    const card = document.createElement("article");
    card.className = "ticket-card";

    const heading = document.createElement("h4");
    heading.setAttribute("dir", "auto");
    heading.textContent = String(ticket.ticket_id || "Ticket");
    card.appendChild(heading);

    const status = document.createElement("p");
    status.className = "ticket-status";
    status.setAttribute("dir", "auto");
    status.textContent = `Status: ${ticket.status || "open"}`;
    card.appendChild(status);

    const summary = document.createElement("p");
    summary.setAttribute("dir", "auto");
    summary.textContent = String(ticket.summary || "");
    card.appendChild(summary);

    if (ticket.order_id) {
      const order = document.createElement("p");
      order.setAttribute("dir", "auto");
      order.textContent = `Order: ${ticket.order_id}`;
      card.appendChild(order);
    }

    const reply = document.createElement("p");
    reply.className = "staff-reply";
    reply.setAttribute("dir", "auto");
    reply.textContent = ticket.staff_reply
      ? `Staff reply: ${ticket.staff_reply}`
      : "Staff reply: not yet";
    card.appendChild(reply);

    ticketsList.appendChild(card);
  }
}

async function loadTickets() {
  ticketsPanel.hidden = false;
  ticketsButton.setAttribute("aria-expanded", "true");
  ticketsStatus.textContent = "Loading tickets…";
  ticketsList.replaceChildren();

  try {
    const data = await apiRequest("/api/tickets");
    renderTickets(data.tickets);
  } catch (error) {
    if (!error.sessionExpired) {
      ticketsStatus.textContent = error.message;
    }
  }
}

function closeTickets() {
  ticketsPanel.hidden = true;
  ticketsButton.setAttribute("aria-expanded", "false");
}

function toggleTickets() {
  if (ticketsPanel.hidden) {
    loadTickets();
  } else {
    closeTickets();
  }
}

function newChat() {
  if (isSending) {
    return;
  }
  currentChatId = createChatId();
  clearConversation();
  closeTickets();
  messageInput.value = "";
  messageInput.focus();
}

function talkToPerson() {
  sendMessage("I want to talk to a person");
}

async function logout() {
  try {
    await apiRequest("/api/logout", { method: "POST" });
  } catch (error) {
    // The local session is cleared even when the server cannot be reached.
  } finally {
    clearSession();
    showLogin("");
  }
}

loginForm.addEventListener("submit", login);
messageForm.addEventListener("submit", (event) => {
  event.preventDefault();
  sendMessage(messageInput.value);
});
messageInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    sendMessage(messageInput.value);
  }
});
ticketsButton.addEventListener("click", toggleTickets);
closeTicketsButton.addEventListener("click", closeTickets);
newChatButton.addEventListener("click", newChat);
talkButton.addEventListener("click", talkToPerson);
logoutButton.addEventListener("click", logout);

if (sessionToken) {
  showChat();
} else {
  showLogin("");
}
