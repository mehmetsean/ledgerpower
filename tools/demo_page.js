(function () {
  "use strict";
  var rows = JSON.parse(document.getElementById("rows").textContent);
  var picker = document.getElementById("asof");
  var box = document.getElementById("component");
  var note = document.getElementById("shown");
  var day = "";
  var control = new Tzk.AgingBuckets(function () {
    var parts = day.split("-").map(Number);
    var date = new Date(2000, 0, 1);
    date.setFullYear(parts[0], parts[1] - 1, parts[2]);
    return date;
  });

  function record(row) {
    var values = { vendor: "", dueDate: row[2], amountCents: row[3] };
    return {
      getRecordId: function () { return row[0]; },
      getValue: function (name) { return values[name]; }
    };
  }

  function context(open) {
    var records = {};
    open.forEach(function (row) { records[row[0]] = record(row); });
    return {
      parameters: {
        invoices: {
          loading: false,
          sortedRecordIds: open.map(function (row) { return row[0]; }),
          records: records,
          paging: { hasNextPage: false, loadNextPage: function () {} }
        }
      }
    };
  }

  function show() {
    day = picker.value;
    if (!/^\d{4}-\d{2}-\d{2}$/.test(day)) {
      box.replaceChildren();
      note.textContent = "Pick a date.";
      return;
    }
    var open = rows.filter(function (row) {
      return row[1] <= day && (row[4] === "" || row[4] > day);
    });
    control.updateView(context(open));
    note.textContent = open.length + " open invoices on " + day + " (synthetic data).";
  }

  control.init({}, function () {}, {}, box);
  picker.addEventListener("input", show);
  picker.addEventListener("change", show);
  show();
})();
