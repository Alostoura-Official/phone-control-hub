# Phone Control Hub — R backend (Core API controller)
#
# Implements the Core API command set from docs/API.md as an R script instead
# of an HTTP server: devices, shell, tap, swipe, key, text, screenshot, apps,
# info. Every command returns a data.frame (or a character vector) and is
# safe to call from R Markdown reports or Shiny apps.
#
# Usage:
#   Rscript control.R devices
#   Rscript control.R info -s emulator-5554
#   Rscript control.R tap -s emulator-5554 540 1200
#
# Or inside an R session:
#   source("control.R")
#   pch_devices()
#   pch_tap("emulator-5554", 540, 1200)
#
# Requires: base R only (system2 spawns the `adb` binary).

# ---------------------------------------------------------------------------
# Low-level ADB wrappers
# ---------------------------------------------------------------------------

pch_adb <- function(args) {
  out <- suppressWarnings(system2("adb", args, stdout = TRUE, stderr = TRUE))
  if (is.null(attr(out, "status")) || attr(out, "status") == 0) {
    as.character(out)
  } else {
    stop("adb error: ", paste(out, collapse = "\n"), call. = FALSE)
  }
}

pch_shell <- function(serial, command) {
  pch_adb(c("-s", serial, "shell", command))
}

# ---------------------------------------------------------------------------
# Core API functions
# ---------------------------------------------------------------------------

#' List connected devices as a data.frame(serial, state).
pch_devices <- function() {
  out <- pch_adb("devices")
  rows <- list()
  for (line in tail(out, -1)) {
    parts <- strsplit(trimws(line), "\\s+")[[1]]
    if (length(parts) >= 2) {
      rows[[length(rows) + 1]] <- data.frame(serial = parts[1], state = parts[2],
                                             stringsAsFactors = FALSE)
    }
  }
  if (length(rows) == 0) return(data.frame(serial = character(), state = character()))
  do.call(rbind, rows)
}

#' Run a shell command on the device; returns the output lines.
pch_shell_command <- function(serial, command) {
  if (is.null(command) || !nzchar(trimws(command))) {
    stop("command must be a non-empty string", call. = FALSE)
  }
  pch_shell(serial, command)
}

#' Tap the screen at (x, y).
pch_tap <- function(serial, x, y) {
  pch_shell(serial, sprintf("input tap %d %d", as.integer(x), as.integer(y)))
  invisible(TRUE)
}

#' Swipe from (x1,y1) to (x2,y2) over `duration` ms (default 300).
pch_swipe <- function(serial, x1, y1, x2, y2, duration = 300) {
  pch_shell(serial, sprintf("input swipe %d %d %d %d %d",
                            as.integer(x1), as.integer(y1),
                            as.integer(x2), as.integer(y2),
                            as.integer(duration)))
  invisible(TRUE)
}

#' Press a key code (3=HOME, 4=BACK, 66=ENTER, ...).
pch_key <- function(serial, keycode) {
  pch_shell(serial, sprintf("input keyevent %d", as.integer(keycode)))
  invisible(TRUE)
}

#' Type text (URL-encoded automatically).
pch_text <- function(serial, text) {
  encoded <- URLencode(text, reserved = TRUE)
  pch_shell(serial, sprintf("input text '%s'", encoded))
  invisible(TRUE)
}

#' Save a screenshot to out_path (a local PNG file).
pch_screenshot <- function(serial, out_path) {
  tmp <- tempfile(fileext = ".png")
  on.exit(unlink(tmp), add = TRUE)
  # pull the raw PNG through stdout using base64 to survive text-mode adb
  b64 <- pch_shell(serial, "screencap -p | base64")
  raw <- jsonlite_raw_from_base64(paste(b64, collapse = ""))
  writeBin(raw, out_path)
  message("saved ", out_path, " (", length(raw), " bytes)")
  invisible(out_path)
}

#' Minimal base64 -> raw decoder (no external packages).
jsonlite_raw_from_base64 <- function(b64) {
  b64 <- gsub("\\s", "", b64)
  chars <- strsplit(b64, "")[[1]]
  alphabet <- c(LETTERS, letters, as.character(0:9), "+", "/")
  values <- match(chars, alphabet) - 1  # NA -> padding '='
  values[is.na(values)] <- 0
  # process in groups of 4 -> 3 bytes
  n <- length(values) %/% 4 * 4
  out <- raw()
  for (i in seq(1, n, by = 4)) {
    v <- values[i] * 262144 + values[i + 1] * 4096 + values[i + 2] * 64 + values[i + 3]
    out <- c(out, as.raw(c(v %/% 65536, (v %/% 256) %% 256, v %% 256)))
  }
  # strip padding bytes
  if (length(chars) > 0 && tail(chars, 1) == "=") out <- head(out, -1)
  if (length(chars) > 1 && tail(chars, 2)[1] == "=") out <- head(out, -1)
  out
}

#' List installed packages as a data.frame(package, apk_path).
pch_apps <- function(serial) {
  out <- pch_shell(serial, "pm list packages -f")
  rows <- list()
  for (line in out) {
    line <- trimws(line)
    if (startsWith(line, "package:")) {
      rest <- substr(line, 9, nchar(line))
      eq <- regexpr("=", rest, fixed = TRUE)
      if (eq > 0) {
        rows[[length(rows) + 1]] <- data.frame(
          package = substr(rest, eq + 1, nchar(rest)),
          apk_path = substr(rest, 1, eq - 1),
          stringsAsFactors = FALSE)
      }
    }
  }
  if (length(rows) == 0) return(data.frame(package = character(), apk_path = character()))
  apps <- do.call(rbind, rows)
  apps[order(apps$package), ]
}

#' Device properties (getprop) as a named character vector.
pch_info <- function(serial) {
  out <- pch_shell(serial, "getprop")
  props <- character(0)
  for (line in out) {
    m <- regmatches(line, regexec("^\\[(.+?)\\]: \\[(.*?)\\]", line))[[1]]
    if (length(m) == 3) props[m[2]] <- m[3]
  }
  props
}

#' Battery status as a named list (best effort).
pch_battery <- function(serial) {
  out <- pch_shell(serial, "dumpsys battery")
  wanted <- c("level", "status", "powered", "health", "temperature", "voltage")
  result <- list()
  for (line in out) {
    m <- regmatches(line, regexec("^\\s*(\\w[\\w ]*?): (.+?)\\s*$", line))[[1]]
    if (length(m) == 3) {
      key <- tolower(m[2])
      if (key %in% wanted) result[[key]] <- m[3]
    }
  }
  result
}

# ---------------------------------------------------------------------------
# CLI interface: Rscript control.R <command> [-s SERIAL] [ARGS...]
# ---------------------------------------------------------------------------

if (sys.nframe() == 0L) {  # running as a script
  args <- commandArgs(trailingOnly = TRUE)
  help_text <- paste(
    "Phone Control Hub (r) — Core API CLI",
    "",
    "USAGE: Rscript control.R <COMMAND> [-s SERIAL] [ARGS...]",
    "",
    "COMMANDS:",
    "  devices                          List connected devices",
    "  shell   -s SERIAL <command>      Run a shell command",
    "  tap     -s SERIAL <x> <y>        Tap the screen",
    "  swipe   -s SERIAL <x1> <y1> <x2> <y2> [ms]",
    "  key     -s SERIAL <keycode>      Press a key",
    "  text    -s SERIAL <text>         Type text",
    "  screenshot -s SERIAL <out.png>   Save a screenshot",
    "  apps    -s SERIAL                List installed packages",
    "  info    -s SERIAL                Device properties",
    "  battery -s SERIAL                Battery status",
    sep = "\n")

  if (length(args) == 0 || args[1] %in% c("-h", "--help")) {
    cat(help_text, "\n")
    quit(status = if (length(args) == 0) 2 else 0)
  }

  command <- args[1]
  serial <- NULL
  pos <- character(0)
  i <- 2
  while (i <= length(args)) {
    if (args[i] == "-s") {
      if (i == length(args)) stop("-s requires a serial value", call. = FALSE)
      serial <- args[i + 1]
      i <- i + 2
    } else {
      pos <- c(pos, args[i])
      i <- i + 1
    }
  }

  tryCatch({
    if (command == "devices") {
      print(pch_devices())
    } else if (command == "shell") {
      if (is.null(serial) || length(pos) == 0) stop("usage: shell -s SERIAL <command>", call. = FALSE)
      cat(pch_shell_command(serial, paste(pos, collapse = " ")), sep = "\n")
    } else if (command == "tap") {
      if (is.null(serial) || length(pos) < 2) stop("usage: tap -s SERIAL <x> <y>", call. = FALSE)
      pch_tap(serial, pos[1], pos[2])
      cat("ok\n")
    } else if (command == "swipe") {
      if (is.null(serial) || length(pos) < 4) stop("usage: swipe -s SERIAL <x1> <y1> <x2> <y2> [ms]", call. = FALSE)
      dur <- if (length(pos) >= 5) as.integer(pos[5]) else 300L
      pch_swipe(serial, pos[1], pos[2], pos[3], pos[4], dur)
      cat("ok\n")
    } else if (command == "key") {
      if (is.null(serial) || length(pos) < 1) stop("usage: key -s SERIAL <keycode>", call. = FALSE)
      pch_key(serial, pos[1])
      cat("ok\n")
    } else if (command == "text") {
      if (is.null(serial) || length(pos) < 1) stop("usage: text -s SERIAL <text>", call. = FALSE)
      pch_text(serial, paste(pos, collapse = " "))
      cat("ok\n")
    } else if (command == "screenshot") {
      if (is.null(serial) || length(pos) < 1) stop("usage: screenshot -s SERIAL <out.png>", call. = FALSE)
      pch_screenshot(serial, pos[1])
    } else if (command == "apps") {
      if (is.null(serial)) stop("apps requires -s SERIAL", call. = FALSE)
      print(pch_apps(serial))
    } else if (command == "info") {
      if (is.null(serial)) stop("info requires -s SERIAL", call. = FALSE)
      print(pch_info(serial))
    } else if (command == "battery") {
      if (is.null(serial)) stop("battery requires -s SERIAL", call. = FALSE)
      print(pch_battery(serial))
    } else {
      stop("unknown command: ", command, call. = FALSE)
    }
  }, error = function(e) {
    message(conditionMessage(e))
    quit(status = 1)
  })
}
