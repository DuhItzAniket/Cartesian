//! `cartesian-cli export-dataset`.

use std::io::BufWriter;
use std::path::Path;

use abscissa::{DatasetGenConfig, DatasetGenerator, ExportOptions, ExportStats, ShardFormat};

pub const USAGE: &str = "usage: cartesian-cli export-dataset [--num-samples N] [--seed S] [--threads T]
    [--out FILE.jsonl[.gz] | --out-dir DIR [--shards K] [--plain]]
    [--raster | --no-raster] [--egraph NODES] [--json-summary]

Shards are gzip-compressed with 64x64 images unless --plain or --no-raster is given.
A single --out file contains no images unless --raster is given.
Defaults: 1000 samples, written to /tmp/cartesian_rust_dataset.jsonl.";

struct Arguments {
    num_samples: usize,
    out: String,
    out_dir: Option<String>,
    shards: usize,
    config: DatasetGenConfig,
    threads: usize,
    plain: bool,
    raster: Option<bool>,
    json: bool,
}

fn parse(args: &[String]) -> Result<Arguments, String> {
    let mut a = Arguments {
        num_samples: 1000,
        out: "/tmp/cartesian_rust_dataset.jsonl".to_string(),
        out_dir: None,
        shards: 1,
        config: DatasetGenConfig { seed: 0xCA7E_51A4_2026_0013, ..DatasetGenConfig::default() },
        threads: 0,
        plain: false,
        raster: None,
        json: false,
    };
    fn number<T: std::str::FromStr>(name: &str, value: Option<&String>) -> Result<T, String> {
        value
            .ok_or_else(|| format!("{} needs a value", name))?
            .parse()
            .map_err(|_| format!("invalid value for {}", name))
    }
    let mut it = args.iter();
    while let Some(arg) = it.next() {
        match arg.as_str() {
            "--num-samples" => a.num_samples = number(arg, it.next())?,
            "--out" => a.out = number(arg, it.next())?,
            "--out-dir" => a.out_dir = Some(number(arg, it.next())?),
            "--shards" => a.shards = number(arg, it.next())?,
            "--seed" => a.config.seed = number(arg, it.next())?,
            "--threads" => a.threads = number(arg, it.next())?,
            "--egraph" => {
                a.config.use_egraph = true;
                a.config.egraph_max_states = number(arg, it.next())?;
            }
            "--plain" => a.plain = true,
            "--raster" => a.raster = Some(true),
            "--no-raster" => a.raster = Some(false),
            "--json-summary" => a.json = true,
            other => return Err(format!("unknown argument {}", other)),
        }
    }
    Ok(a)
}

fn report(stats: &ExportStats, shards: usize, target: &str, json: bool) {
    if json {
        println!(
            "{{\n  \"num_samples\": {},\n  \"unique_targets_per_task\": {},\n  \"duplicates_rejected\": {},\n  \"num_shards\": {},\n  \"disambiguate_tasks\": true,\n  \"explicit_1d\": {},\n  \"implicit_2d\": {},\n  \"symbolic_diff\": {},\n  \"train\": {},\n  \"val\": {},\n  \"test\": {},\n  \"total_bytes\": {},\n  \"elapsed_secs\": {:.6},\n  \"samples_per_sec\": {:.2}\n}}",
            stats.num_samples,
            stats.num_samples,
            stats.duplicates_rejected,
            shards,
            stats.explicit_1d,
            stats.implicit_2d,
            stats.symbolic_diff,
            stats.train,
            stats.val,
            stats.test,
            stats.total_bytes,
            stats.elapsed_secs,
            stats.samples_per_sec
        );
    } else {
        println!(
            "[abscissa] exported {} records with distinct targets per task ({} duplicates rejected) in {} file(s) -> {}: {} explicit_1d, {} implicit_2d, {} symbolic_diff; train/val/test {}/{}/{}; {} bytes in {:.3}s ({:.1} samples/s)",
            stats.num_samples,
            stats.duplicates_rejected,
            shards,
            target,
            stats.explicit_1d,
            stats.implicit_2d,
            stats.symbolic_diff,
            stats.train,
            stats.val,
            stats.test,
            stats.total_bytes,
            stats.elapsed_secs,
            stats.samples_per_sec
        );
    }
}

pub fn run(args: &[String]) -> i32 {
    let a = match parse(args) {
        Ok(a) => a,
        Err(message) => {
            eprintln!("{}\n{}", message, USAGE);
            return 2;
        }
    };
    let mut generator = DatasetGenerator::new(a.config);
    let result = match &a.out_dir {
        Some(dir) => {
            let format = if a.plain { ShardFormat::Jsonl } else { ShardFormat::JsonlGz };
            let options =
                ExportOptions { threads: a.threads, format, raster: a.raster.unwrap_or(true) };
            generator
                .export_sharded_dataset_with(a.num_samples, a.shards, Path::new(dir), &options)
                .map(|s| (s.totals, s.shards.len(), dir))
        }
        None => {
            let gz = a.out.ends_with(".gz");
            let format = if gz { ShardFormat::JsonlGz } else { ShardFormat::Jsonl };
            let options =
                ExportOptions { threads: a.threads, format, raster: a.raster.unwrap_or(false) };
            std::fs::File::create(&a.out)
                .and_then(|f| {
                    let mut writer = BufWriter::with_capacity(256 * 1024, f);
                    generator.export_records(a.num_samples, &options, &mut writer)
                })
                .map(|s| (s, 1, &a.out))
        }
    };
    match result {
        Ok((stats, shards, target)) => {
            report(&stats, shards, target, a.json);
            0
        }
        Err(e) => {
            eprintln!("export failed: {}", e);
            1
        }
    }
}
