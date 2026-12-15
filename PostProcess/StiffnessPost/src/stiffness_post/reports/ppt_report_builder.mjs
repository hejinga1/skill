import fs from "node:fs/promises";
import path from "node:path";
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";

async function importRuntimeModule(packageName) {
  const nodeModules = process.env.RUNTIME_NODE_MODULES;
  if (!nodeModules || !path.isAbsolute(nodeModules)) {
    throw new Error("RUNTIME_NODE_MODULES must point to the bundled Node modules directory.");
  }
  const requireFromRuntime = createRequire(path.join(nodeModules, "__runtime__.cjs"));
  const entrypoint = requireFromRuntime.resolve(packageName);
  return import(pathToFileURL(entrypoint).href);
}

function slidesOf(presentation) {
  if (Array.isArray(presentation.slides?.items)) return presentation.slides.items;
  return Array.from(
    { length: presentation.slides.count },
    (_, index) => presentation.slides.getItem(index),
  );
}

function parseInspect(snapshot) {
  return String(snapshot.ndjson || "")
    .split(/\r?\n/)
    .filter(Boolean)
    .map((line) => JSON.parse(line));
}

function bbox(record) {
  return Array.isArray(record.bbox) ? record.bbox : [0, 0, 0, 0];
}

function textRecords(records, slideNumber) {
  return records.filter(
    (record) => record.slide === slideNumber && record.kind === "textbox",
  );
}

function setInheritedText(presentation, record, value) {
  if (!record) throw new Error("Could not resolve an inherited text target.");
  const target = presentation.resolve(record.id);
  if (record.text && target.text && typeof target.text.replace === "function") {
    target.text.replace(record.text, String(value));
  } else {
    target.text = String(value);
  }
}

function resultCells(entry) {
  if (!entry) return ["", "", ""];
  return [
    String(entry.odb_name || ""),
    String(entry.cracking_limit_force || ""),
    String(entry.stiffness || ""),
  ];
}

function buildTableRows(config) {
  const groups = Array.isArray(config.summary_groups)
    ? config.summary_groups
    : (Array.isArray(config.groups) ? config.groups : []);
  const frontRows = groups.length ? groups.map((group) => group.front || null) : [null];
  const reverseRows = config.all_untagged
    ? [null]
    : (groups.length ? groups.map((group) => group.reverse || null) : [null]);

  const values = [["方向", "中框材料", "开裂极限力 N", "刚度 N/mm"]];
  const frontStart = values.length;
  for (const entry of frontRows) values.push(["", ...resultCells(entry)]);
  const reverseStart = values.length;
  for (const entry of reverseRows) values.push(["", ...resultCells(entry)]);
  values[frontStart][0] = "正面";
  values[reverseStart][0] = "背面";
  return {
    values,
    frontStart,
    frontCount: frontRows.length,
    reverseStart,
    reverseCount: reverseRows.length,
  };
}

function replaceSummaryTable(presentation, slide, records, config) {
  const source = records.find((record) => record.slide === 2 && record.kind === "table");
  if (!source) throw new Error("The summary table was not found on template slide 2.");
  const frame = bbox(source);
  const oldTable = presentation.resolve(source.id);
  slide.tables.deleteById(oldTable.id);

  const tableData = buildTableRows(config);
  const rowCount = tableData.values.length;
  const height = Math.min(260, rowCount * 40);
  const top = rowCount <= 5 ? frame[1] + (frame[3] - height) / 2 : frame[1];
  const table = slide.tables.add({
    rows: rowCount,
    columns: 4,
    left: frame[0],
    top,
    width: frame[2],
    height,
    columnWidths: [frame[2] / 4, frame[2] / 4, frame[2] / 4, frame[2] / 4],
    values: tableData.values,
  });

  table.borders.assign({ style: "solid", fill: "#000000", width: 1 });
  table.cells.block({ row: 0, column: 0, rowCount, columnCount: 4 }).assign({
    fill: "#FFFFFF",
    textStyle: {
      fontSize: 18.67,
      typeface: "Microsoft YaHei",
      color: "#000000",
      alignment: "center",
    },
    anchor: "middle",
    margins: { left: 5, right: 5, top: 2, bottom: 2 },
    borders: { style: "solid", fill: "#000000", width: 1 },
  });
  table.cells.block({ row: 1, column: 1, rowCount: rowCount - 1, columnCount: 3 }).assign({
    textStyle: {
      fontSize: 16,
      typeface: "Microsoft YaHei",
      color: "#000000",
      alignment: "center",
    },
  });

  if (tableData.frontCount > 1) {
    table.merge({
      startRow: tableData.frontStart,
      endRow: tableData.frontStart + tableData.frontCount - 1,
      startColumn: 0,
      endColumn: 0,
    });
  }
  if (tableData.reverseCount > 1) {
    table.merge({
      startRow: tableData.reverseStart,
      endRow: tableData.reverseStart + tableData.reverseCount - 1,
      startColumn: 0,
      endColumn: 0,
    });
  }
}

async function writeBlob(outputPath, blob) {
  await fs.mkdir(path.dirname(outputPath), { recursive: true });
  await fs.writeFile(outputPath, new Uint8Array(await blob.arrayBuffer()));
}

async function main() {
  const configPath = process.argv[2];
  if (!configPath) throw new Error("Usage: node ppt_report_builder.mjs <config.json>");
  const config = JSON.parse(await fs.readFile(configPath, "utf8"));
  const templatePath = path.resolve(config.template_path);
  const outputPath = path.resolve(config.output_path);
  const groups = Array.isArray(config.groups) && config.groups.length ? config.groups : [{ base_name: "", front: null, reverse: null }];
  const starterPptxPath = config.starter_path ? path.resolve(config.starter_path) : "";
  const sourcePath = starterPptxPath || templatePath;

  const { FileBlob, PresentationFile } = await importRuntimeModule("@oai/artifact-tool");
  const presentation = await PresentationFile.importPptx(await FileBlob.load(sourcePath));

  if (!config.starter_path) {
    const originals = [...slidesOf(presentation)];
    if (originals.length < 4) throw new Error("The PPT template must contain at least four slides.");
    const selected = [
      originals[0].duplicate(),
      originals[1].duplicate(),
      ...groups.map(() => originals[2].duplicate()),
      originals[originals.length - 1].duplicate(),
    ];
    for (const slide of originals) slide.delete();
    selected.forEach((slide, index) => slide.moveTo(index));
  }

  const slides = slidesOf(presentation);
  if (slides.length !== groups.length + 3) {
    throw new Error(`Unexpected output slide count: ${slides.length}; expected ${groups.length + 3}.`);
  }

  let records = parseInspect(await presentation.inspect({
    kind: "slide,textbox,shape,image,table,layout",
    maxChars: 200000,
  }));

  const slide1Text = textRecords(records, 1);
  setInheritedText(presentation, slide1Text.find((r) => bbox(r)[1] >= 380), `仿真部 ${config.report_date}`);

  const slide2Text = textRecords(records, 2);
  setInheritedText(presentation, slide2Text.find((r) => bbox(r)[1] < 80), "三杆弯仿真结果");
  replaceSummaryTable(presentation, slides[1], records, config);

  for (let index = 0; index < groups.length; index += 1) {
    const slideNumber = index + 3;
    const group = groups[index];
    const text = textRecords(records, slideNumber);
    setInheritedText(presentation, text.find((r) => bbox(r)[1] < 80), "动图");
    setInheritedText(
      presentation,
      text.find((r) => bbox(r)[1] >= 100 && bbox(r)[1] < 200),
      group.base_name || "",
    );
    setInheritedText(
      presentation,
      text.find((r) => bbox(r)[0] < 640 && bbox(r)[1] > 400),
      group.front ? "正面" : "",
    );
    setInheritedText(
      presentation,
      text.find((r) => bbox(r)[0] >= 640 && bbox(r)[1] > 400),
      group.reverse ? "背面" : "",
    );
    for (const imageRecord of records.filter((r) => r.slide === slideNumber && r.kind === "image")) {
      presentation.resolve(imageRecord.id).delete();
    }
  }

  await fs.mkdir(path.dirname(outputPath), { recursive: true });
  const pptx = await PresentationFile.exportPptx(presentation);
  await pptx.save(outputPath);

  if (config.qa_dir) {
    const qaDir = path.resolve(config.qa_dir);
    await fs.mkdir(qaDir, { recursive: true });
    for (let index = 0; index < slides.length; index += 1) {
      const stem = `slide-${String(index + 1).padStart(2, "0")}`;
      await writeBlob(
        path.join(qaDir, `${stem}.png`),
        await presentation.export({ slide: slides[index], format: "png", scale: 1 }),
      );
      const layout = await slides[index].export({ format: "layout" });
      await fs.writeFile(path.join(qaDir, `${stem}.layout.json`), await layout.text());
    }
    await writeBlob(
      path.join(qaDir, "montage.webp"),
      await presentation.export({ format: "webp", montage: true, scale: 1 }),
    );
  }

  process.stdout.write(`${outputPath}\n`);
  // The Windows graphics runtime can fault during native teardown after all
  // awaited exports are complete. Exit explicitly once the PPTX and QA files
  // are safely written.
  process.exit(0);
}

main().catch((error) => {
  console.error(error.stack || error.message || String(error));
  process.exit(1);
});
