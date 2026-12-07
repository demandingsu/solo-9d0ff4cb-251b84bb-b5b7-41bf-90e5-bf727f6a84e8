/* 裁绳页：管理“扫碰杆对”动态行（最多 12 对），提交前重新连续编号并同步计数。 */
(function () {
  "use strict";

  var rowsWrap = document.getElementById("pair-rows");
  if (!rowsWrap) return;
  var countInput = document.getElementById("pair-count");
  var countHint = document.getElementById("pair-count-hint");
  var addBtn = document.getElementById("add-pair");
  var tpl = document.getElementById("pair-template");
  var form = document.getElementById("rope-form");
  var MAX_PAIRS = 12;

  function rows() {
    return Array.prototype.slice.call(rowsWrap.querySelectorAll(".pair-row"));
  }

  function renumber() {
    rows().forEach(function (row, i) {
      row.dataset.i = String(i);
      var no = row.querySelector(".pair-no");
      if (no) no.textContent = String(i + 1);
      row.querySelectorAll("select").forEach(function (sel) {
        sel.name = sel.name.replace(/pair-\d+-(a|b)$/, "pair-" + i + "-$1");
      });
    });
    var n = rows().length;
    if (countInput) countInput.value = String(n);
    if (countHint) countHint.textContent = "已列 " + n + " 行，有效杆对最多 " + MAX_PAIRS + " 对";
    if (addBtn) addBtn.disabled = n >= MAX_PAIRS;
  }

  if (addBtn) {
    addBtn.addEventListener("click", function () {
      if (rows().length >= MAX_PAIRS) return;
      var i = rows().length;
      var holder = document.createElement("div");
      holder.innerHTML = tpl.innerHTML.replace(/__I__/g, String(i)).trim();
      var node = holder.firstElementChild;
      if (node) rowsWrap.appendChild(node);
      renumber();
      if (node && node.scrollIntoView) {
        node.scrollIntoView({ behavior: "smooth", block: "center" });
      }
    });
  }

  rowsWrap.addEventListener("click", function (ev) {
    var removeBtn = ev.target.closest ? ev.target.closest(".remove-pair") : null;
    if (!removeBtn) return;
    var row = removeBtn.closest(".pair-row");
    if (row) row.remove();
    renumber();
  });

  if (form) {
    form.addEventListener("submit", renumber);
  }

  renumber();
})();
