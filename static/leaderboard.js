// static/leaderboard.js
document.addEventListener("DOMContentLoaded", () => {
  const tbody = document.getElementById("leaderboard-body");
  const pagination = document.getElementById("pagination");
  const searchInput = document.getElementById("search-input");
  const myRankBox = document.getElementById("my-rank-box");
  const btnRefresh = document.getElementById("btn-refresh");
  const btnTop10 = document.getElementById("btn-top10");

  let currentPage = 1;
  let perPage = 15;
  let searchQuery = "";

  function formatDate(s) {
    if (!s || s === "N/A") return "N/A";
    try {
      const date = new Date(s);
      const now = new Date();
      const diffMs = now - date;
      const diffMins = Math.floor(diffMs / 60000);
      const diffHours = Math.floor(diffMs / 3600000);
      const diffDays = Math.floor(diffMs / 86400000);
      
      if (diffMins < 1) return "Just now";
      if (diffMins < 60) return `${diffMins}m ago`;
      if (diffHours < 24) return `${diffHours}h ago`;
      if (diffDays < 7) return `${diffDays}d ago`;
      return date.toLocaleDateString();
    } catch {
      return s;
    }
  }

  function getRankDisplay(rank) {
    if (rank === 1) return '<span class="medal gold">🥇</span>';
    if (rank === 2) return '<span class="medal silver">🥈</span>';
    if (rank === 3) return '<span class="medal bronze">🥉</span>';
    return `<span class="rank-number">#${rank}</span>`;
  }

  function getAccuracyBadgeClass(accuracy) {
    if (accuracy >= 90) return 'accuracy-excellent';
    if (accuracy >= 75) return 'accuracy-good';
    if (accuracy >= 60) return 'accuracy-fair';
    return 'accuracy-poor';
  }

  function getInitials(username) {
    return username ? username.charAt(0).toUpperCase() : '?';
  }

  function renderRows(rows) {
    tbody.innerHTML = "";
    if (!rows || rows.length === 0) {
      tbody.innerHTML = `
        <tr>
          <td colspan="7" class="text-center py-5">
            <div class="empty-state">
              <i class="fas fa-search" style="font-size: 3rem; color: #ccc; margin-bottom: 1rem;"></i>
              <p style="color: var(--text-color);">No users found. Try adjusting your search.</p>
            </div>
          </td>
        </tr>
      `;
      return;
    }
    rows.forEach((r, index) => {
      const tr = document.createElement("tr");
      tr.className = `leaderboard-row ${r.rank <= 3 ? `rank-${r.rank}` : ''}`;
      tr.setAttribute('data-rank', r.rank);
      tr.style.animationDelay = `${index * 0.03}s`;
      tr.innerHTML = `
        <td class="rank-cell">${getRankDisplay(r.rank)}</td>
        <td class="user-cell">
          <span class="avatar-circle">${getInitials(r.username)}</span>
          <strong>${r.username || 'Unknown'}</strong>
        </td>
        <td>
          <span class="badge accuracy-badge ${getAccuracyBadgeClass(r.accuracy)}" data-accuracy="${r.accuracy}">
            ${r.accuracy}%
          </span>
        </td>
        <td class="stat-value">${r.total_correct || 0}</td>
        <td class="stat-value">${r.total_questions || 0}</td>
        <td class="stat-value">${r.total_quizzes || 0}</td>
        <td class="last-active">${formatDate(r.last_active)}</td>
      `;
      tbody.appendChild(tr);
    });
  }

  function renderPagination(total, page) {
    pagination.innerHTML = "";
    const totalPages = Math.max(1, Math.ceil(total / perPage));
    if (totalPages <= 1) return;

    // Simple: show up to 7 page buttons centered around current
    const maxButtons = 7;
    let start = Math.max(1, page - Math.floor(maxButtons / 2));
    let end = Math.min(totalPages, start + maxButtons - 1);
    if (end - start < maxButtons - 1) start = Math.max(1, end - maxButtons + 1);

    // Prev
    const prevBtn = document.createElement("button");
    prevBtn.className = "btn btn-sm";
    prevBtn.innerHTML = '<i class="fas fa-chevron-left"></i> Prev';
    prevBtn.disabled = page <= 1;
    if (page > 1) {
      prevBtn.addEventListener("click", () => loadLeaderboard(page - 1));
    }
    pagination.appendChild(prevBtn);

    // First page
    if (start > 1) {
      const firstBtn = document.createElement("button");
      firstBtn.className = "btn btn-sm";
      firstBtn.textContent = "1";
      firstBtn.addEventListener("click", () => loadLeaderboard(1));
      pagination.appendChild(firstBtn);
      if (start > 2) {
        const ellipsis = document.createElement("span");
        ellipsis.className = "pagination-ellipsis";
        ellipsis.textContent = "...";
        pagination.appendChild(ellipsis);
      }
    }

    for (let i = start; i <= end; i++) {
      const b = document.createElement("button");
      b.className = `btn btn-sm ${i === page ? 'active' : ''}`;
      b.textContent = i;
      b.dataset.page = i;
      b.addEventListener("click", () => loadLeaderboard(i));
      pagination.appendChild(b);
    }

    // Last page
    if (end < totalPages) {
      if (end < totalPages - 1) {
        const ellipsis = document.createElement("span");
        ellipsis.className = "pagination-ellipsis";
        ellipsis.textContent = "...";
        pagination.appendChild(ellipsis);
      }
      const lastBtn = document.createElement("button");
      lastBtn.className = "btn btn-sm";
      lastBtn.textContent = totalPages;
      lastBtn.addEventListener("click", () => loadLeaderboard(totalPages));
      pagination.appendChild(lastBtn);
    }

    // Next
    const nextBtn = document.createElement("button");
    nextBtn.className = "btn btn-sm";
    nextBtn.innerHTML = 'Next <i class="fas fa-chevron-right"></i>';
    nextBtn.disabled = page >= totalPages;
    if (page < totalPages) {
      nextBtn.addEventListener("click", () => loadLeaderboard(page + 1));
    }
    pagination.appendChild(nextBtn);
  }

  async function loadLeaderboard(page = 1) {
    currentPage = page;
    const q = encodeURIComponent(searchQuery || "");
    try {
      const res = await fetch(`/api/leaderboard?page=${page}&per_page=${perPage}&search=${q}`);
      const data = await res.json();
      if (!data.success) {
        renderRows([]);
        myRankBox.innerHTML = `<div class="alert alert-warning p-2 mb-0">Could not load leaderboard.</div>`;
        return;
      }
      renderRows(data.leaderboard || []);
      renderPagination(data.total || 0, page);
      loadMyRank(); // update the my-rank box
    } catch (err) {
      console.error("Leaderboard error:", err);
      renderRows([]);
      myRankBox.innerHTML = `<div class="alert alert-danger p-2 mb-0">Error loading data.</div>`;
    }
  }

  async function loadMyRank() {
    try {
      const ures = await fetch("/api/user-info");
      const udata = await ures.json();
      if (!udata.success) {
        myRankBox.innerHTML = `
          <div class="my-rank-card">
            <div class="my-rank-header">
              <i class="fas fa-user-circle"></i>
              <span>Your Rank</span>
            </div>
            <p class="my-rank-message">Sign in to see your rank</p>
          </div>
        `;
        return;
      }
      const res = await fetch(`/api/leaderboard?per_page=9999`);
      const data = await res.json();
      if (!data.success) {
        myRankBox.innerHTML = `
          <div class="my-rank-card">
            <div class="my-rank-header">
              <i class="fas fa-exclamation-triangle"></i>
              <span>Rank Unavailable</span>
            </div>
          </div>
        `;
        return;
      }
      const rows = data.leaderboard || [];
      const me = rows.find(r => r.user_id === udata.id);
      if (me) {
        const rankDisplay = me.rank <= 3 
          ? getRankDisplay(me.rank) 
          : `<span class="rank-number-large">#${me.rank}</span>`;
        myRankBox.innerHTML = `
          <div class="my-rank-card ${me.rank <= 3 ? `rank-${me.rank}` : ''}">
            <div class="my-rank-header">
              <i class="fas fa-trophy"></i>
              <span>Your Rank</span>
            </div>
            <div class="my-rank-display">
              ${rankDisplay}
              <div class="my-rank-username">${me.username}</div>
            </div>
            <div class="my-rank-stats">
              <div class="my-rank-stat">
                <span class="stat-label">Accuracy</span>
                <span class="badge accuracy-badge ${getAccuracyBadgeClass(me.accuracy)}">${me.accuracy}%</span>
              </div>
              <div class="my-rank-stat">
                <span class="stat-label">Correct</span>
                <span class="stat-value-small">${me.total_correct}</span>
              </div>
            </div>
          </div>
        `;
      } else {
        myRankBox.innerHTML = `
          <div class="my-rank-card">
            <div class="my-rank-header">
              <i class="fas fa-chart-line"></i>
              <span>Get Started</span>
            </div>
            <p class="my-rank-message">You're not ranked yet. Take quizzes to appear on the leaderboard!</p>
          </div>
        `;
      }
    } catch (e) {
      console.error("My rank error:", e);
      myRankBox.innerHTML = `
        <div class="my-rank-card">
          <div class="my-rank-header">
            <i class="fas fa-exclamation-circle"></i>
            <span>Error</span>
          </div>
          <p class="my-rank-message">Unable to fetch rank</p>
        </div>
      `;
    }
  }

  // UI actions
  searchInput.addEventListener("input", (e) => {
    searchQuery = e.target.value.trim();
    // small debounce
    if (window._lb_search_timeout) clearTimeout(window._lb_search_timeout);
    window._lb_search_timeout = setTimeout(() => loadLeaderboard(1), 300);
  });

  btnRefresh.addEventListener("click", () => loadLeaderboard(currentPage));

  btnTop10.addEventListener("click", () => {
    perPage = 10;
    loadLeaderboard(1);
    // after a short delay revert perPage to default so pagination behaves normally
    setTimeout(() => { perPage = 15; }, 1000);
  });

  // initial load
  loadLeaderboard(1);
});
