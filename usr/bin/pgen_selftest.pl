#!/usr/bin/perl
#
# pgen_selftest.pl - PGenerator+ signal self-test.
#
# Walks the output through a fixed set of signal modes (SDR RGB/YCbCr,
# HDR10, HLG, Dolby Vision), draws test windows with known codes and reads
# back what the vc4 plane scans out (pgen_scanout via PGenerator_cmd.pl
# SCANOUT_PROBE), plus the measured link depth, the range CSC, the connector
# range property and the infoframes: AVI format, range, colorimetry and VIC,
# the DRM (HDR) metadata field by field, the Dolby Vision VSIF. The expected
# values are in PGSelfTestCheck.pm. The Full Test then draws through the
# connections of the calibration clients (PGSelfTestClients.pm), which its
# signal modes do not touch. Results go to a JSON state file the WebUI polls.
# The user's signal settings are put back at the end, also on cancel and on
# error.
#
# Usage: pgen_selftest.pl <state_file> [quick|full]
# Started by webui.pm (POST /api/selftest/start); runs as the daemon user.
#
use strict;
use warnings;
use IO::Socket::INET;
use IO::Select;
use JSON::PP ();
use MIME::Base64 qw(encode_base64);
use Time::HiRes qw(sleep time);
use lib "/usr/share/PGenerator";
use PGSelfTestCheck;
use PGSelfTestClients;
use PGSignalCheck ();
use PGEdidDolby ();

my $state_file=shift || "/tmp/pgen-selftest.json";
my $set=lc(shift || "full");
my $cancel_file="/tmp/pgen-selftest.cancel";
my $var_dir="/var/lib/PGenerator";
my $command_file="$var_dir/running/operations.txt";
my $JSON=JSON::PP->new->utf8->canonical;
# The daemon removes a stale cancel file before it launches this script; one
# that exists now is a cancel sent during start-up.

#
# Scenarios. "codes" are drawn as BITS=10 windows, "codes8" as BITS=8 windows
# (an 8-bit pattern on a deeper link, e.g. G1 plates and test images),
# "codes12" as 12-bit source codes (SOURCE_MAX=4095) on the 10-bit link.
# Each entry is [label, r, g, b]. The Y'CbCr colours are expected by the
# matrix the AVI colorimetry names, so SDR Y'CbCr sets BT.709 explicitly.
#
my @grey10=(["Black",64,64,64],["Black +1",65,65,65],["Grey 50 %",502,502,502],["Grey 75 %",721,721,721],["White",940,940,940]);
my @grey8=(["8-bit black",16,16,16],["8-bit grey",126,126,126],["8-bit white",235,235,235]);
# One 8-bit colour on the Y'CbCr links: it reads back the matrix encode of an
# 8-bit pattern on the 10-bit link, Round[(219 E' + 16) x 4] (BT.709 /
# BT.2020 at n = 10), which is not the 8-bit code times 4 (PiTPG 2.0.6).
my @colour8=(["8-bit colour",100,50,120]);
my @colour10=(["Red 75 %",721,64,64],["Green 50 %",64,502,64],["Blue 50 %",64,64,502]);
my @grey12=(["12-bit grey",2011,2011,2011]);
my @scenarios=(
 { id=>"sdr_rgb_lim_8", group=>"SDR", label=>"RGB Limited", depth=>8,
   config=>{signal_mode=>"sdr",color_format=>"0",max_bpc=>"8",rgb_quant_range=>"1"},
   range=>"LIMITED", codes8=>[["Black",16,16,16],["Grey 50 %",126,126,126],["Grey 75 %",180,180,180],["White",235,235,235],["Red 75 %",180,16,16]] },
 { id=>"sdr_rgb_lim_10", group=>"SDR", label=>"RGB Limited", depth=>10,
   config=>{signal_mode=>"sdr",color_format=>"0",max_bpc=>"10",rgb_quant_range=>"1"},
   range=>"LIMITED", codes=>[@grey10,["Red 75 %",721,64,64]], codes8=>[@grey8], codes12=>[@grey12] },
 { id=>"sdr_rgb_full_10", group=>"SDR", label=>"RGB Full", depth=>10,
   config=>{signal_mode=>"sdr",color_format=>"0",max_bpc=>"10",rgb_quant_range=>"2"},
   range=>"FULL", codes=>[["Black",0,0,0],["Black +1",1,1,1],["Grey 50 %",513,513,513],["Grey 75 %",767,767,767],["Blue 75 %",0,0,767]],
   codes8=>[["8-bit black",0,0,0],["8-bit grey",128,128,128],["8-bit white",255,255,255]],
   codes12=>[["12-bit grey",2050,2050,2050]] },
 { id=>"sdr_ycc422_10", group=>"SDR", label=>"YCbCr 4:2:2", depth=>10,
   config=>{signal_mode=>"sdr",color_format=>"2",max_bpc=>"10",rgb_quant_range=>"1",colorimetry=>"2"},
   codes=>[@grey10,@colour10], codes8=>[@grey8,@colour8] },
 { id=>"sdr_ycc444_10", group=>"SDR", label=>"YCbCr 4:4:4", depth=>10,
   config=>{signal_mode=>"sdr",color_format=>"1",max_bpc=>"10",rgb_quant_range=>"1",colorimetry=>"2"},
   codes=>[@grey10,@colour10], codes8=>[@grey8,@colour8], codes12=>[@grey12] },
 { id=>"hdr10_rgb_lim_10", group=>"HDR10", label=>"RGB Limited", depth=>10,
   config=>{signal_mode=>"hdr10",color_format=>"0",max_bpc=>"10",rgb_quant_range=>"1"},
   range=>"LIMITED", codes=>[@grey10,["Red 75 %",721,64,64]], codes8=>[@grey8], drm=>1 },
 { id=>"hdr10_ycc422_10", group=>"HDR10", label=>"YCbCr 4:2:2", depth=>10,
   config=>{signal_mode=>"hdr10",color_format=>"2",max_bpc=>"10",rgb_quant_range=>"1"},
   codes=>[@grey10,@colour10], codes8=>[@grey8,@colour8], drm=>1 },
 { id=>"hdr10_ycc444_10", group=>"HDR10", label=>"YCbCr 4:4:4", depth=>10,
   config=>{signal_mode=>"hdr10",color_format=>"1",max_bpc=>"10",rgb_quant_range=>"1"},
   codes=>[@grey10,@colour10], codes8=>[@grey8,@colour8], codes12=>[@grey12], drm=>1 },
 # SDR straight after HDR10 (both sets): the HDR (DRM) infoframe must be
 # gone again, not only absent in an SDR mode the run started in. Without a
 # DRM infoframe read on the output right before it (HDR10 refused by the
 # display, its switch failed, or it sent none) it proves nothing and is not
 # run. HLG -> Dolby Vision stays the Full Test's other switch out of HDR.
 # 8-bit RGB, the SDR mode every timing up to 3840x2160 at 60 Hz carries
 # (594 MHz): at 4K50/60 10-bit RGB needs 742.5 MHz, more than the 600 MHz
 # of a Pi 4 or Pi 5 (PGSignalCheck), so as 10-bit it would be refused
 # wherever HDR10 4:2:2 before it runs. Seen on a Pi 5 at 4K60 before this
 # mode existed (issue #37, 3.0.4): 10-bit RGB refused, HDR10 4:2:2 accepted.
 { id=>"sdr_after_hdr_rgb_lim_8", group=>"Back to SDR", label=>"RGB Limited", depth=>8,
   config=>{signal_mode=>"sdr",color_format=>"0",max_bpc=>"8",rgb_quant_range=>"1"},
   range=>"LIMITED", codes8=>[["Black",16,16,16],["Grey 50 %",126,126,126],["Grey 75 %",180,180,180],["White",235,235,235]], after_hdr=>1 },
 { id=>"hlg_rgb_lim_10", group=>"HLG", label=>"RGB Limited", depth=>10,
   config=>{signal_mode=>"hlg",color_format=>"0",max_bpc=>"10",rgb_quant_range=>"1"},
   range=>"LIMITED", codes=>[@grey10,["Red 75 %",721,64,64]], drm=>1 },
 { id=>"hlg_ycc444_10", group=>"HLG", label=>"YCbCr 4:4:4", depth=>10,
   config=>{signal_mode=>"hlg",color_format=>"1",max_bpc=>"10",rgb_quant_range=>"1"},
   codes=>[@grey10,@colour10], drm=>1 },
 # Standard DV tunnels 12-bit YCbCr 4:2:2 in full-range 8-bit RGB. At 8 bpc
 # the 8-bit framebuffer holds the packed bytes exactly (a 10 bpc surface
 # rescales them), so this mode is pinned to 8 bpc. range is the signal (the
 # AVI says Full); the window codes are limited-range sources, and the
 # renderer normalises SOURCE_RANGE=FULL by the whole code range
 # (ofApp::doviSourceFull), so source_range says what they are.
 { id=>"dv_std_rgb_8", group=>"Dolby Vision", label=>"Standard", depth=>8,
   config=>{signal_mode=>"dv",dv_transport=>"standard",max_bpc=>"8"},
   range=>"FULL", source_range=>"LIMITED", tunnel=>1, codes=>[@grey10], codes8=>[@grey8] },
 { id=>"lldv_ycc422_12", group=>"Dolby Vision", label=>"Low Latency", depth=>12,
   config=>{signal_mode=>"dv",dv_transport=>"lldv"},
   codes=>[@grey10], codes8=>[@grey8] },
);
# The Quick Check: HDR10 in 4:2:2 and 4:4:4, so that at 3840x2160 50/60 Hz,
# where the 10-bit RGB and 4:4:4 modes need 742.5 MHz and are refused, HDR10
# 4:2:2 (594 MHz) and back to SDR still run (maintainer 2026-11-23).
@scenarios=grep { $_->{id}=~/^(sdr_rgb_lim_10|sdr_ycc444_10|hdr10_ycc422_10|hdr10_ycc444_10|sdr_after_hdr_rgb_lim_8)$/ } @scenarios if($set eq "quick");

# The Full Test's second part: the client connections, after the modes.
my @walks=($set eq "quick") ? () : @PGSelfTestClients::WALKS;

my %state=(
 state=>"running", message=>"Preparing the self-test.", set=>$set, pid=>$$,
 started=>int(time()), finished=>0, step=>0, steps=>0, current=>"",
 scenarios=>[ (map { &result_entry($_->{id},$_->{group},$_->{label},$_->{depth}) } @scenarios),
              (map { &result_entry($_->{id},"Client",$_->{label},"8/10") } @walks) ],
);
sub result_entry {
 my ($id,$group,$label,$depth)=@_;
 return { id=>$id, group=>$group, label=>$label, depth=>$depth, status=>"pending", note=>"", link=>{}, checks=>[], passed=>0, total=>0 };
}
sub window_count { my $sc=shift; return scalar(@{$sc->{codes} || []})+scalar(@{$sc->{codes8} || []})+scalar(@{$sc->{codes12} || []}); }
$state{steps}+=1+&window_count($_) for(@scenarios);
$state{steps}+=1+scalar(@{$_->{steps}}) for(@walks);

# 1 when the status was replaced. Otherwise the WebUI keeps showing an older
# run: say so once on stderr (the daemon's /tmp/pgen-selftest.log).
my $state_warned=0;
sub write_state {
 my $tmp="$state_file.$$.tmp";
 my $fh;
 return 1 if(open($fh,">",$tmp) && print($fh $JSON->encode(\%state)) && close($fh) && rename($tmp,$state_file));
 my $why="$!";
 unlink($tmp);
 print STDERR "pgen_selftest: cannot write the status file $state_file: $why\n" if(!$state_warned++);
 return 0;
}

sub http {
 my ($method,$path,$body)=@_;
 my $sock=IO::Socket::INET->new(PeerAddr=>"127.0.0.1",PeerPort=>80,Proto=>"tcp",Timeout=>10) or return (0,"");
 $body="" if(!defined($body));
 my $req="$method $path HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n";
 $req.="Content-Type: application/json\r\nContent-Length: ".length($body)."\r\n" if($method eq "POST");
 print $sock $req."\r\n".$body;
 my $resp="";
 my $deadline=time()+40;
 my $sel=IO::Select->new($sock);
 while(time() < $deadline) {
  # Bounded wait per read: a stalled daemon must not hang the test forever.
  last if(!$sel->can_read($deadline-time()));
  my $n=sysread($sock,my $buf,65536);
  last if(!$n);
  $resp.=$buf;
 }
 close($sock);
 my ($code)=$resp=~/^HTTP\/1\.\d (\d+)/;
 my ($payload)=$resp=~/\r\n\r\n(.*)$/s;
 return ($code || 0,defined($payload) ? $payload : "");
}

sub http_json {
 my ($method,$path,$body)=@_;
 my ($code,$payload)=&http($method,$path,$body);
 my $data=eval { $JSON->decode($payload) };
 return ($code,$data || {});
}

sub cancelled { return -e $cancel_file; }

sub calibration_busy {
 my ($code,$info)=&http_json("GET","/api/info");
 return 0 if($code != 200);
 my $cal=$info->{calibration} || {};
 return ($cal->{connected} && "$cal->{connected}" ne "0" && "$cal->{connected}" ne "false") ? ($cal->{software} || "Calibration software") : 0;
}

# Apply signal settings through the WebUI path and wait for the renderer.
# Returns (error, refusal): a refusal is a mode the board or display cannot
# carry (PGSignalCheck.pm), not a failure.
sub apply_config {
 my $config=shift;
 # "selftest" tells the daemon this switch is ours: it keeps the user's
 # pre-Dolby-Vision values (pre_dv_*) instead of saving the scenario's.
 my $body=$JSON->encode({%$config,selftest=>1});
 my ($code,$res)=&http_json("POST","/api/config",$body);
 return ("",$res->{message} || "Not possible with this display.") if($code == 200 && $res->{refused});
 return "The settings were refused (HTTP $code)." if($code != 200 || ($res->{status} || "") ne "ok");
 if($res->{restart_id}) {
  my $deadline=time()+75;
  while(time() < $deadline) {
   sleep(0.5);
   my ($c,$st)=&http_json("GET","/api/restart/status?id=$res->{restart_id}");
   my $s=$st->{state} || "";
   return "" if($s eq "ready");
   if($s eq "error") {
    # The daemon's own text usually names the renderer already.
    my $m=$st->{message} || "";
    return ($m=~/^The renderer/) ? $m : "The renderer did not start".($m ne "" ? ": $m" : ".");
   }
  }
  return "The renderer restart did not finish within 75 seconds.";
 }
 sleep(1.0);
 return "";
}

sub sudo_cmd {
 my @args=@_;
 my $env=join(" ",map { encode_base64($_,"") } @args);
 local $ENV{PG_CMD}=$env;
 my $out=`timeout 15 sudo /usr/bin/PGenerator_cmd.pl 2>/dev/null`;
 return defined($out) ? $out : "";
}

# The scanned-out plane: the largest one with a decodable, mapped buffer.
# Without one, error says why, in three kinds: "no-plane" (pgen_scanout ran
# and no plane holds a framebuffer: nothing is scanned out), a plane the
# probe found but could not read (unreadable 1, error is pgen_scanout's
# word: no-handle, map-dumb, mmap, tiled, unsupported-format,
# region-outside, or no-area for an answer without one; width and height
# are the plane's), or a probe that did not answer (probe 1: no output, or
# an ERR before any plane).
sub scanout {
 my ($x,$y,$w,$h)=@_;
 my $out=&sudo_cmd("SCANOUT_PROBE",$x,$y,$w,$h);
 my (@planes,$cur,$probe_err);
 foreach my $line (split(/\n/,$out)) {
  if($line=~/^FB .*width=(\d+) height=(\d+) format=(\S+) bits=(\d+)/) {
   $cur={ width=>$1, height=>$2, format=>$3, bits=>$4 };
   push(@planes,$cur);
  } elsif($cur && $line=~/^AREA .* r=(\d+)-(\d+) g=(\d+)-(\d+) b=(\d+)-(\d+)/) {
   $cur->{area}=[[$1,$2],[$3,$4],[$5,$6]];
  } elsif($cur && $line=~/^ERR (\S+)/) {
   $cur->{error}=$1;
  } elsif(!$cur && $line=~/^ERR (.*?)\s*$/) {
   $probe_err=$1;
  }
 }
 my @good=sort { $b->{width}*$b->{height} <=> $a->{width}*$a->{height} } grep { $_->{area} } @planes;
 return $good[0] if(@good);
 if(!@planes) {
  return { error=>"no-plane" } if(defined($probe_err) && $probe_err eq "no-plane");
  return { error=>"probe: ".(defined($probe_err) && $probe_err ne "" ? $probe_err : ($out=~/\S/ ? "output not understood" : "no output")), probe=>1 };
 }
 my ($big)=sort { $b->{width}*$b->{height} <=> $a->{width}*$a->{height} } @planes;
 return { error=>($big->{error} || "no-area"), unreadable=>1, width=>$big->{width}, height=>$big->{height}, format=>$big->{format} };
}

# Whether the probe did not answer or could not map the plane: that says
# nothing about the scanout. No plane, or one it cannot decode, does.
sub scan_unread { my $plane=shift; return ($plane->{probe} || ($plane->{error} || "")=~/^(?:no-handle|map-dumb|mmap)$/) ? 1 : 0; }

# The scanned-out size and the probe's answer. Right after a switch the
# renderer's first frame may not be committed yet, so "no plane" is asked
# again for up to 1.5 s before it counts.
sub screen_size {
 my $plane;
 for(my $try=0;$try<4;$try++) {
  sleep(0.5) if($try);
  $plane=&scanout(0,0,1,1);
  last if(($plane->{error} || "") ne "no-plane");
 }
 return ($plane->{width} || 0,$plane->{height} || 0,$plane);
}

sub hdmi_regs {
 my %reg;
 foreach my $status (sort glob("/sys/class/drm/card*-HDMI-A-*/status")) {
  open(my $fh,"<",$status) or next;
  my $s=<$fh>;
  close($fh);
  next if(!defined($s) || $s!~/^connected/);
  my ($port)=$status=~/HDMI-A-(\d+)\/status$/;
  my ($file)=glob("/sys/kernel/debug/dri/*/hdmi".($port-1)."_regs");
  last if(!$file || !open(my $rf,"<",$file));
  while(my $line=<$rf>) { $reg{$1}=hex($2) if($line=~/^\s*(\w+)\s*=\s*0x([0-9a-fA-F]+)/); }
  close($rf);
  last;
 }
 return %reg;
}

sub hdmi_connected {
 foreach my $status (glob("/sys/class/drm/card*-HDMI-A-*/status")) {
  open(my $fh,"<",$status) or next;
  my $s=<$fh>;
  close($fh);
  return 1 if(defined($s) && $s=~/^connected/);
 }
 return 0;
}

sub quant_range_prop {
 my $out=`timeout 5 modetest -M vc4 -c 2>/dev/null`;
 my ($p)=$out=~/rgb quant range:.*?value:\s*(\d+)/s;
 return defined($p) ? int($p) : -1;
}

# Last infoframe burst in the kernel log: AVI bytes and whether a DRM (HDR)
# frame followed it. A dmesg killed half way leaves part of the log, whose
# last frame is one of an earlier scenario: nothing is taken from it.
sub infoframes {
 my $dmesg=`timeout 3 dmesg 2>/dev/null`;
 my $unread=(!defined($dmesg) || $dmesg eq "" || $?) ? 1 : 0;
 $dmesg="" if($unread);
 my ($avi,$drm)=("","");
 foreach my $line (split(/\n/,$dmesg)) {
  if($line=~/AVI IF:\s*(.+)/) { $avi=$1; $drm=""; }
  if($line=~/DRM IF:\s*(.+)/) { $drm=$1; }
 }
 my @b=map { hex($_) } ($avi=~/([0-9a-fA-F]{2})/g);
 return { bytes=>\@b, drm=>($drm ne "" ? 1 : 0), count=>scalar(() = $dmesg=~/AVI IF:/g), unread=>$unread };
}

# The vendor infoframe on the wire: the bytes the HDMI block sends, read from
# its packet RAM (pgen_hdmi_packet, as root through PGenerator_cmd.pl) on the
# Pi 4 and the Pi 5, on BiasiLinux and on the Bookworm image alike. Kernel
# state (the DOVI_OUTPUT_METADATA connector blob, the slot gate) proves
# nothing about the cable and is never read here: when the packet RAM cannot
# be read the answer is "unreadable" (not verified), never a pass.
sub vendor_infoframe {
 my $line=&sudo_cmd("HDMI_PACKET",1) // "";
 return { kind=>"unreadable", label=>&packet_unread_why($line,1) }
  if($line!~/^slot=1 enabled=(\d) type=([0-9a-f]{2}) version=([0-9a-f]{2}) length=([0-9a-f]{2}) bytes=([0-9a-f:]*)/m);
 my ($on,$type,$ver,$len,@b)=($1,hex($2),hex($3),hex($4),map { hex($_) } split(/:/,$5));
 return { kind=>"none", label=>"none" } if($on ne "1");
 return { kind=>"unreadable", label=>"slot 1 line cut short" } if(&slot_line_cut($line,1));
 my $label=sprintf("infoframe type 0x%02x",$type);
 return { kind=>"other", label=>$label } if($type != 0x81);
 # Checksum byte first, then the payload: type + version + length + all
 # bytes sum to 0 (mod 256).
 return { kind=>"other", label=>"vendor infoframe, ".scalar(@b)." of ".($len+1)." bytes" } if(@b < $len+1 || $len < 4);
 my $sum=$type+$ver+$len;
 $sum+=$b[$_] for(0..$len);
 return { kind=>"other", label=>"vendor infoframe with a bad checksum" } if($sum & 0xff);
 my $oui=sprintf("%02x:%02x:%02x",$b[3],$b[2],$b[1]);
 # The bytes the DV forms differ in, for dv_vsif_form_check.
 my %bytes=(oui=>$oui,length=>$len,pb4=>$b[4],pb5=>$b[5],pb=>[@b[1..$len]]);
 # Both DV vendor frames are version 1 (the Pi sends 81:01:1b and 81:01:18).
 return { kind=>"other", label=>sprintf("vendor infoframe, OUI %s, version 0x%02x",$oui,$ver) } if($ver != 1);
 if($oui eq "00:d0:46") {
  return { kind=>"other", label=>sprintf("Dolby VSIF with length 0x%02x instead of 0x1b",$len) } if($len != 0x1b);
  # PB4 bit 1 Dolby_Vision_Signal, bit 0 Low_Latency; the renderer's "off"
  # frame carries the OUI with both clear.
  return { kind=>"Dolby VSIF", label=>"Dolby VSIF", %bytes } if(($b[4] & 0x03) == 0x03);
  # Standard DV in the Dolby form, as pitpgd 2.0.3 sends it for a v1-12 or
  # v2 VSVDB (dv_vsif_build; the patched vc4.ko, patch_vc4_dv_vsif.py):
  # Dolby_Vision_Signal without Low_Latency.
  return { kind=>"Standard DV VSIF", label=>"Standard DV VSIF (Dolby form)", %bytes } if(($b[4] & 0x03) == 0x02);
  return { kind=>"other", label=>sprintf("Dolby VSIF without the low-latency DV signal (PB4 0x%02x)",$b[4]) };
 }
 return { kind=>"Standard DV VSIF", label=>"Standard DV VSIF", %bytes } if($oui eq "00:0c:03" && $len == 0x18);
 return { kind=>"other", label=>"vendor infoframe, OUI $oui, length ".sprintf("0x%02x",$len), oui=>$oui };
}

# 1 when the running vc4.ko can send the DV VSIF forms a dv_vsif_form
# override names (patch_vc4_dv_vsif.py, srcversion ...HMVS; webui.pm
# webui_vc4_dv_vsif_forms reads the same file), 0 for another module,
# undef when the file cannot be read.
our $vc4_srcversion_file="/sys/module/vc4/srcversion";
sub vc4_dv_vsif_forms {
 open(my $fh,"<",$vc4_srcversion_file) or return undef;
 my $v=<$fh>;
 close($fh);
 return undef if(!defined($v) || $v!~/\S/);
 return ($v=~/HMVS/) ? 1 : 0;
}

# A DV mode's vendor infoframe, in two steps: the conf's dv_vsif_form /
# dv_ll_bt2020 against the daemon's rule (PGEdidDolby::dolby_vsif_form:
# no override since 2026-11-25, so the kernel's frames go out as
# PGenerator 1.6 sends them, whatever the display's Dolby block says; a
# value left from an older conf fails here), then the whole frame on the
# wire against the conf's form (PGSelfTestCheck::dv_vsif_expect /
# dv_vsif_payload, the bytes tools/signal_audit/audit_infoframes.pl
# expects). A module without the VSIF patch (no reboot after an update)
# fails a form that needs it, with that named. The signalling check only
# proves that a DV frame goes out, both HDMI 1.4b and Dolby form count
# there. Added only in DV and when that check found a DV frame of the
# transport; without the conf (GET /api/config failed) or the module
# version a step is not verified, never a pass.
sub dv_vsif_form_check {
 my ($entry,$sc,$conf,$vsif,$module_forms)=@_;
 return if(($sc->{config}{signal_mode} || "") ne "dv");
 my $transport=(($sc->{config}{dv_transport} || "") eq "standard") ? "standard" : "lldv";
 my $want_kind=($transport eq "standard") ? "Standard DV VSIF" : "Dolby VSIF";
 return if(($vsif->{kind} || "") ne $want_kind || !defined($vsif->{pb4}));
 my $got=PGSelfTestCheck::dv_vsif_describe($vsif);
 if(ref($conf) ne "HASH" || !%$conf) {
  add_check($entry,"Dolby Vision VSIF form","form from the conf","not verified (conf not readable), read $got",0,1);
  $entry->{unverified}=1;
  return;
 }
 my ($form,$bt2020)=PGEdidDolby::dolby_vsif_form();
 my $name=sub {
  my ($f,$b)=@_;
  return "none (kernel form, as PGenerator 1.6)" if($f eq "" && $b eq "");
  return join(", ",($f eq "1" ? "HDMI 1.4b form (dv_vsif_form 1)" : $f eq "2" ? "Dolby form (dv_vsif_form 2)" : $f ne "" ? "dv_vsif_form $f" : ()),
                   ($b eq "1" ? "low latency PB5 0x10 (dv_ll_bt2020 1)" : $b ne "" ? "dv_ll_bt2020 $b" : ()));
 };
 my ($cf,$cb)=(defined($conf->{dv_vsif_form}) ? "$conf->{dv_vsif_form}" : "",defined($conf->{dv_ll_bt2020}) ? "$conf->{dv_ll_bt2020}" : "");
 add_check($entry,"Dolby Vision VSIF override",$name->($form,$bt2020),$name->($cf,$cb),($cf eq $form && $cb eq $bt2020));
 my $want=PGSelfTestCheck::dv_vsif_expect($transport,$conf->{dv_vsif_form},$conf->{dv_ll_bt2020},1);
 my $needs_patch=(($want->{form} // "") !~ /kernel/) ? 1 : 0;
 if($needs_patch && !defined $module_forms) {
  add_check($entry,"Dolby Vision VSIF form","form from the conf","not verified (vc4 module version not readable), read $got",0,1);
  $entry->{unverified}=1;
  return;
 }
 my @exp=PGSelfTestCheck::dv_vsif_payload($want);
 my @pb=@{$vsif->{pb} || []};
 my ($i)=grep { !defined($pb[$_]) || $pb[$_] != $exp[$_] } (0..$#exp);
 my $ok=($vsif->{oui} eq $want->{oui} && $vsif->{length} == $want->{length} && @pb == @exp && !defined($i)) ? 1 : 0;
 $got.=sprintf(", PB%d 0x%02x instead of 0x%02x",$i+1,$pb[$i] // 0,$exp[$i]) if(defined($i) && $i > 4);
 $got.=" (vc4.ko without the VSIF patch: reboot after the update)" if(!$ok && $needs_patch && defined($module_forms) && !$module_forms);
 add_check($entry,"Dolby Vision VSIF form",$want->{form}.": ".PGSelfTestCheck::dv_vsif_describe($want).", PB6 and up 0",$got,$ok);
}

# The kernel's atomic state (debugfs, readable by the daemon user), from
# the DRM device whose CRTC drives an HDMI connector: the scanned-out mode
# for the VIC check.
sub dri_state {
 foreach my $file (sort glob("/sys/kernel/debug/dri/*/state")) {
  open(my $fh,"<",$file) or next;
  local $/;
  my $text=<$fh>;
  close($fh);
  return $text if(defined($text) && PGSelfTestCheck::crtc_mode_from_state($text));
 }
 return "";
}

# AVI checksum, colorimetry and VIC, and the DRM metadata field by field,
# against what the mode must signal (PGSelfTestCheck.pm names the sources).
# $conf is the daemon's conf after the switch; $state_text the debugfs
# state; $drm_line the packet RAM line of slot 7 (HDMI_PACKET).
sub infoframe_checks {
 my ($entry,$sc,$format,$conf,$avi_bytes,$state_text,$drm_line)=@_;
 my $mode=$sc->{config}{signal_mode} || "sdr";
 # No AVI: the caller has reported why (slot 2 off, no AVI in it, or not
 # read). The caller hands over only frames avi_fields decodes.
 my $avi=PGSelfTestCheck::avi_fields($avi_bytes);
 if($avi) {
  my $tag=&avi_source_tag($entry->{link}{avi_source});
  add_check($entry,"AVI checksum$tag","valid",$avi->{checksum_ok} ? "valid" : "invalid",$avi->{checksum_ok});
  if(!%$conf) {
   add_check($entry,"AVI colorimetry$tag","per the settings","not verified (settings unreadable)",0,1);
   $entry->{unverified}=1;
  } else {
   my $want=PGSelfTestCheck::avi_colorimetry_expect($mode,$format,$conf->{colorimetry},$sc->{config}{dv_transport});
   add_check($entry,"AVI colorimetry$tag",PGSelfTestCheck::colorimetry_name(@$want),PGSelfTestCheck::colorimetry_name($avi->{C},$avi->{EC}),
             $avi->{C} == $want->[0] && ($want->[0] != 3 || $avi->{EC} == $want->[1]));
  }
  my $crtc=PGSelfTestCheck::crtc_mode_from_state($state_text);
  if(!$crtc) {
   add_check($entry,"AVI VIC$tag","the mode's VIC","not verified (scanned-out mode unreadable), sent VIC $avi->{VIC}",0,1);
   $entry->{unverified}=1;
  } else {
   my ($ok,$info,$expect)=PGSelfTestCheck::vic_verdict($avi->{VIC},PGSelfTestCheck::cea_vic_for_mode($crtc));
   add_check($entry,"AVI VIC$tag","$expect ($crtc->{name}, $crtc->{vrefresh} Hz)","VIC $avi->{VIC}",$ok,$info);
  }
 }
 return if(!$sc->{drm});
 my $eotf=($mode eq "hlg") ? 3 : 2;
 my $want=%$conf ? PGSelfTestCheck::drm_expect($eotf,$conf) : undef;
 my $what=($eotf == 3) ? "HLG, no mastering metadata" : "ST 2084";
 if(!$want) {
  my $why=%$conf ? "primaries ".(defined($conf->{primaries}) ? $conf->{primaries} : "unset")." name no standard gamut" : "settings unreadable";
  add_check($entry,"HDR metadata fields",$what,"not judged ($why)",0,1);
  return;
 }
 if($eotf == 2) {
  $what.=", ".$PGSelfTestCheck::PRIMARIES_NAME[$conf->{primaries}].", ".($want->[18]+($want->[19] << 8))."/".sprintf("%.4f",($want->[20]+($want->[21] << 8))/10000)." cd/m2".
         ", MaxCLL ".($want->[22]+($want->[23] << 8)).", MaxFALL ".($want->[24]+($want->[25] << 8));
 }
 my $pkt=PGSelfTestCheck::packet_fields($drm_line,7);
 # Slot 7 on, its whole body read (pgen_hdmi_packet prints PB0..PB27, cut
 # to the header's length), but the header names more bytes than the slot
 # holds: what is sent is no whole DRM infoframe, a failure. Fewer bytes
 # than that is a line cut short on the way: not verified.
 if(!$pkt && ($drm_line // "")=~/^slot=7 enabled=1 type=([0-9a-f]{2}) version=[0-9a-f]{2} length=([0-9a-f]{2}) bytes=([0-9a-f:]*)/m) {
  my ($t7,$l7,$n7)=($1,$2,scalar(split(/:/,$3)));
  if($n7 >= 28 && hex($l7)+1 > 28) {
   add_check($entry,"HDR metadata fields",$what,"slot 7 on, holding type 0x$t7 length 0x$l7: more than the slot holds, no whole DRM infoframe",0);
   return;
  }
 }
 if(!$pkt) {
  my $why=(($drm_line // "")=~/^slot=7 enabled=1 /m) ? "slot 7 line cut short" : &packet_unread_why($drm_line,7);
  add_check($entry,"HDR metadata fields",$what,"not verified ($why)",0,1);
  $entry->{unverified}=1;
  return;
 }
 # Slot off: nothing is sent, whatever the RAM still holds (a frame of an
 # earlier mode, or random bytes after boot).
 if($pkt->{enabled} ne "1") {
  add_check($entry,"HDR metadata fields",$what,"not sent (slot 7 off)",0);
  return;
 }
 my @diff;
 push(@diff,sprintf("type %02x version %02x length %02x",$pkt->{type},$pkt->{version},$pkt->{length}))
  if($pkt->{type} != 0x87 || $pkt->{version} != 1 || $pkt->{length} != 26);
 push(@diff,"bad checksum") if(!$pkt->{checksum_ok});
 push(@diff,PGSelfTestCheck::drm_differences($pkt->{pb},$want)) if(!@diff);
 add_check($entry,"HDR metadata fields",$what,@diff ? join("; ",@diff) : "as expected",!@diff);
}

sub write_pattern {
 my ($bits,$max,$range,$rgb,$bg,$w,$h)=@_;
 my $s=sqrt(0.10);
 my $pw=int($w*$s); my $ph=int($h*$s);
 my $px=int(($w-$pw)/2); my $py=int(($h-$ph)/2);
 my $pat="PATTERN_NAME=selftest\nBITS=$bits\nSOURCE_MAX=$max\n";
 $pat.="DRAW=RECTANGLE\nDIM=$pw,$ph\nRGB=$rgb\nBG=$bg\nPOSITION=$px,$py\n";
 $pat.="SOURCE_RANGE=$range\n" if($range ne "");
 $pat.="END=1\nFRAME=1\n";
 open(my $fh,">","$command_file.tmp") or return 0;
 print $fh $pat;
 close($fh);
 rename("$command_file.tmp",$command_file) or return 0;
 open(my $rf,">","$var_dir/running/return") or return 0;
 close($rf);
 return 1;
}

# An enabled slot's line without the " source=" field pgen_hdmi_packet ends
# every slot line with: cut short on the way, so the slot was not read, not
# judged. A whole line with too few bytes (a short debugfs AVI) is a frame as
# sent, judged as such.
sub slot_line_cut {
 my ($line,$slot)=@_;
 my ($l)=($line // "")=~/^(slot=$slot enabled=1 .*)$/m;
 return 0 if(!defined($l));
 return $l=~/ source=[a-z-]+\s*$/ ? 0 : 1;
}

# Why pgen_hdmi_packet gave no frame for $slot that can be judged: the
# first ERR line it printed and its gate being unreadable (both when both),
# else no slot line in its output, or no output at all (sudo or the helper
# failed).
sub packet_unread_why {
 my ($line,$slot)=@_;
 $line//="";
 my @why=();
 push(@why,$1) if($line=~/^ERR (.*?)\s*$/m);
 push(@why,"slot $slot gate (HDMI_RAM_PACKET_CONFIG) not readable") if($line=~/^slot=$slot enabled=\?/m);
 return join("; ",@why) if(@why);
 return ($line=~/\S/) ? "no slot $slot line in pgen_hdmi_packet's output" : "no output from pgen_hdmi_packet";
}

# The link depth and the range CSC from the HDMI registers: (depth register,
# bits per channel, CSC register, 1 when the CSC is unity); a register that
# could not be read is undef.
sub link_depth_csc {
 my $reg=shift;
 # The deep colour field as vc4 writes it: 4/5/6 for 8/10/12 bpc (the
 # Pi 4's patched module), 0 for 8 bpc and for 4:2:2 (no deep colour,
 # upstream rpi-6.12.y vc4_hdmi.c vc5_hdmi_set_timings, BCM2711 and
 # BCM2712). A register that is not there is no depth at all.
 my %bpc_for_depth=(0=>8,4=>8,5=>10,6=>12);
 my $dc=$reg->{"HDMI_DEEP_COLOR_CONFIG_1"};
 my $bpc=defined($dc) ? ($bpc_for_depth{$dc & 0xf} || 0) : 0;
 my $csc=$reg->{"HDMI_CSC_12_11"};
 return ($dc,$bpc,$csc,(defined($csc) && ($csc & 0xffff) == 0x2000) ? 1 : 0);
}

# The AVI on the wire: HDMI_PACKET slot 2, the packet RAM as sent, on
# every board and OS (an invalid frame is a failure; the line's source=
# names the kernel's debugfs infoframes/avi when the helper could not map
# the packet RAM). Only when slot 2 cannot be judged (gate or packet RAM
# unreadable, no debugfs copy) does the kernel log's last "AVI IF:" line
# stand in: BiasiLinux's patched 5.10 vc4 writes one at every mode set,
# the Bookworm kernel none. Kernel state is not the cable: its source is
# recorded in link.avi_source and named in every AVI check label. With
# neither the AVI is not verified.
# $if: the kernel log's infoframes. Returns bytes; slot_off: nothing is sent;
# bad: slot 2 is on but holds no AVI the checks can read (another type, too
# short), a failure; why, log_why: why slot 2 and the log could not be judged;
# unread: neither could.
sub avi_on_wire {
 my $if=shift;
 my @avi=();
 my ($avi_slot_off,$avi_source,$avi_bad,$avi_why)=(0,"","","");
 my $pkt2=&sudo_cmd("HDMI_PACKET",2) // "";
 my $p=PGSelfTestCheck::packet_fields($pkt2,2);
 my ($src2)=$pkt2=~/^slot=2 .*? source=([a-z-]+)/m;
 if($p && $p->{enabled} eq "0") {
  $avi_slot_off=1;
  $avi_source=$p->{source} // "";
 } elsif($p && $p->{enabled} eq "1" && defined($p->{pb0}) && ref($p->{pb}) eq "ARRAY" &&
          PGSelfTestCheck::avi_fields([$p->{type},$p->{version},$p->{length},$p->{pb0},@{$p->{pb}}])) {
  @avi=($p->{type},$p->{version},$p->{length},$p->{pb0},@{$p->{pb}});
  $avi_source=$p->{source} // "";
 } elsif(&slot_line_cut($pkt2,2)) {
  $avi_why="slot 2 line cut short";
 } elsif($pkt2=~/^slot=2 enabled=1 type=([0-9a-f]{2}) version=[0-9a-f]{2} length=([0-9a-f]{2})/m) {
  $avi_bad=sprintf("slot 2 on, holding type 0x%s length 0x%s: no AVI infoframe",$1,$2);
  $avi_source=$src2 // "";
 } else {
  $avi_why=&packet_unread_why($pkt2,2);
 }
 my $avi_log_why=$if->{unread} ? "not readable" : @{$if->{bytes}} ? "AVI line not decodable" : "no AVI infoframe";
 if(!$avi_slot_off && !@avi && $avi_bad eq "" && PGSelfTestCheck::avi_fields($if->{bytes})) {
  @avi=@{$if->{bytes}};
  $avi_source="kernel-log";
 }
 my $avi_unread=(!$avi_slot_off && !@avi && $avi_bad eq "") ? 1 : 0;
 return { bytes=>\@avi, slot_off=>$avi_slot_off, source=>$avi_source, bad=>$avi_bad, why=>$avi_why, log_why=>$avi_log_why, unread=>$avi_unread };
}

# The suffix of every AVI check label: where the AVI bytes came from when
# not from the packet RAM (link.avi_source).
sub avi_source_tag {
 my ($source)=@_;
 my %tag=("debugfs"=>" (from the kernel's debugfs, not the packet RAM)","kernel-log"=>" (from the kernel log, not the packet RAM)");
 return $tag{$source // ""} // "";
}

# Expected framebuffer channels for a grey or colour window. $max 4095:
# 12-bit source codes, sent as the 10-bit code BT.2100 Table 9 gives.
sub expected_fb {
 my ($sc,$link_format,$bits,$r,$g,$b,$max)=@_;
 # Standard DV outside a PiTPG session (a self-test is none) sends
 # PGenerator 1.6's tunnel (ofxRPI4Window.cpp pg16_dovi_pattern_frag):
 # 12-bit Y=int(code/max*256)<<4, so a 10-bit window (drawn as code<<2 of
 # 4095) lands on the 8-bit grid, 502 -> 2000; a grey is Cb=Cr=2048. Each
 # pixel carries R=C>>4, G=Y>>4, B=(Y&15)|((C&15)<<4) in an 8-bit unorm, so
 # a grey reads 128, Y>>4, Y&15, and Y 4096 (code max) reads G=255 B=0.
 # The same on a Pi 5: its renderer flavour has the Pi 4's pg16 shaders
 # since 2026-11-23 (pg16_shaders 1; not read back on a Pi 5). A Pi 5
 # renderer without them (PiTPG's codes, 10-bit windows off the grid) fails
 # here (t/selftest_dv_tunnel_range.t).
 if($sc->{tunnel}) {
  my ($s,$m)=($bits == 8) ? ($g,255) : ($g << 2,4095);
  my $y=int($s*256/$m) << 4;
  $y=4080 if($y > 4080);
  return [2048 >> 4,$y >> 4,$y & 15];
 }
 my @c=($r,$g,$b);
 if(($max || 0) == 4095) {
  my $full=($link_format eq "RGB" && ($sc->{range} || "") eq "FULL");
  @c=map { PGSelfTestCheck::code12_to_10($_,$full) } @c;
  $bits=10;
 }
 my $promote=($bits == 8 && $sc->{depth} >= 10);
 if($promote) {
  my $full=($link_format eq "RGB" && ($sc->{range} || "") eq "FULL");
  @c=map { PGSelfTestCheck::rgb_code_at($_,8,10,$full ? "FULL" : "LIMITED") } @c;
 }
 return [@c] if($link_format eq "RGB");
 # Y'CbCr: a grey is Y=code, Cb=Cr neutral; a colour takes the matrix the
 # AVI colorimetry names ($sc->{matrix}). The renderer stores 4:4:4 as
 # Cb,Cr,Y and 4:2:2 as Y,Cb,Cr.
 my $fb_bits=($sc->{depth} >= 10) ? 10 : 8;
 my $neutral=1 << ($fb_bits-1);
 my ($y,$cb,$cr)=($c[0],$neutral,$neutral);
 if($c[0] != $c[1] || $c[1] != $c[2]) {
  return undef if(!$sc->{matrix});
  ($y,$cb,$cr)=@{PGSelfTestCheck::ycc_codes(\@c,$fb_bits,$fb_bits,$sc->{matrix})->[0]};
 }
 return [$cb,$cr,$y] if($link_format eq "YCbCr 4:4:4");
 return [$y,$cb,$cr];
}

sub link_format_for {
 my $sc=shift;
 if(($sc->{config}{signal_mode} || "") eq "dv") {
  return (($sc->{config}{dv_transport} || "") eq "standard") ? "RGB" : "YCbCr 4:2:2";
 }
 my $f=$sc->{config}{color_format} || "0";
 return $f eq "1" ? "YCbCr 4:4:4" : $f eq "2" ? "YCbCr 4:2:2" : "RGB";
}

sub add_check {
 my ($entry,$label,$expect,$got,$ok,$info,$swatch)=@_;
 push(@{$entry->{checks}},{label=>$label,expect=>"$expect",got=>"$got",ok=>($ok ? JSON::PP::true : JSON::PP::false),
                          ($info ? (info=>JSON::PP::true) : ()),($swatch ? (swatch=>$swatch) : ())});
 $entry->{total}++ if(!$info);
 $entry->{passed}++ if($ok && !$info);
 # While its windows are drawn, a mode's score counts against all the
 # checks it will have ("planned", set once the windows are known), not
 # the ones done so far: 1/13, 2/13 ..., where 1/1, 2/2 ... read as a
 # finished result (a Pi 5 tester, 2026-11-23). A window that ends up not
 # verified is not counted, so it leaves the plan too.
 $entry->{planned}-- if($info && defined($entry->{planned}));
}

#
# Saved state of the user's output, restored at the end.
#
my %restore;
sub save_user_state {
 my ($code,$cfg)=&http_json("GET","/api/config");
 return 0 if($code != 200 || !%$cfg);
 # The mode the output runs, from the flags as the server reads them
 # (command.pm signal_mode_from_conf). HCFR writes the flags one by one
 # without signal_mode, so that key can lag behind; it counts only when
 # the conf has no flags at all.
 my $mode;
 if(grep { defined($cfg->{$_}) && "$cfg->{$_}" ne "" } qw(dv_status is_ll_dovi is_std_dovi is_hdr)) {
  $mode=(int($cfg->{dv_status} || 0) || int($cfg->{is_ll_dovi} || 0) || int($cfg->{is_std_dovi} || 0)) ? "dv" :
        int($cfg->{is_hdr} || 0) ? ((int($cfg->{eotf} || 0) == 3) ? "hlg" : "hdr10") : "sdr";
 } else {
  $mode=$cfg->{signal_mode} || "sdr";
 }
 %restore=(signal_mode=>$mode);
 # sdr_colorimetry: the SDR choice the daemon keeps while HDR or DV runs.
 # The SDR Y'CbCr modes set BT.709 and the next switch to HDR stores that
 # there, so it is put back too.
 foreach my $k (qw(color_format max_bpc rgb_quant_range colorimetry sdr_colorimetry dv_transport)) {
  $restore{$k}="$cfg->{$k}" if(defined($cfg->{$k}) && "$cfg->{$k}" ne "");
 }
 # The test's HDR10 and HLG modes set the mastering primaries to P3-D65. (In
 # SDR and Dolby Vision the daemon sets them, whatever is posted.)
 $restore{primaries}="$cfg->{primaries}" if($mode=~/^(?:hdr10|hlg)\z/ && ($cfg->{primaries} // "")=~/^[0-5]\z/);
 # The result holds for this output mode: the WebUI names it and flags the
 # result once the output runs another mode.
 $state{mode_idx}="$cfg->{mode_idx}" if(defined($cfg->{mode_idx}));
 my ($icode,$info)=&http_json("GET","/api/info");
 $state{resolution}=$info->{resolution} if($icode == 200 && ($info->{resolution} || "") ne "");
 return 1;
}

sub restore_user_state {
 return if(!%restore);
 $state{message}="Restoring your signal settings.";
 &write_state();
 my $err=&apply_config({%restore});
 # Leaving Dolby Vision, the daemon treats a format equal to the DV one
 # (LLDV 4:2:2) as a leftover and gives back the format from before DV. A
 # second apply, now outside DV, sets what the user really had.
 if(!$err) {
  my ($code,$cfg)=&http_json("GET","/api/config");
  if($code == 200 && grep { defined($cfg->{$_}) && "$cfg->{$_}" ne $restore{$_} } grep { $_ ne "signal_mode" } keys(%restore)) {
   $err=&apply_config({%restore});
  }
 }
 &http("POST","/api/pattern",'{"name":"stop"}');
 return $err;
}

#
# The client connections (PGSelfTestClients.pm): what a walk needs of the
# daemon and of the output.
#
# The client this script is right now: its door, its socket, the bytes
# received and not looked at yet, the address and port the daemon lists it
# under.
my %client;
# Seconds to wait for an answer: as long as a renderer restart may take.
my $CLIENT_PATIENCE=60;

# Connects as the client of $door. "" or why it could not.
sub client_open {
 my $door=shift;
 my $d=$PGSelfTestClients::DOOR{$door};
 %client=(door=>$d,rx=>"",ip=>"127.0.0.1",port=>0);
 if($d->{dials_in}) {
  my $listen=IO::Socket::INET->new(LocalAddr=>$client{ip},LocalPort=>0,Listen=>1,Proto=>"tcp") or return "no free port ($!)";
  my ($code)=&http("POST","/api/resolve/connect",$JSON->encode({ip=>$client{ip},port=>$listen->sockport+0}));
  return "refused (HTTP $code)" if($code != 200);
  return "the Pi did not connect within 12 seconds" if(!IO::Select->new($listen)->can_read(12));
  $client{sock}=$listen->accept() or return "the connection failed ($!)";
  for(my $try=0;$try<20;$try++) {
   my ($c,$st)=&http_json("GET","/api/resolve/status");
   return "" if($c == 200 && $st->{connected});
   sleep(0.25);
  }
  return "the Pi did not take the connection as Resolve's";
 }
 my ($code,$conf)=&http_json("GET","/api/config");
 my $ip=$conf->{ip_pattern} // "";
 $client{ip}=$ip if($ip=~/^\d+\.\d+\.\d+\.\d+\z/ && $ip ne "0.0.0.0");
 $client{port}=$d->{port};
 $client{port}=$conf->{port_pattern} if($d->{port} == 85 && ($conf->{port_pattern} // "")=~/^\d+\z/);
 $client{sock}=IO::Socket::INET->new(PeerAddr=>$client{ip},PeerPort=>$client{port},Proto=>"tcp",Timeout=>5) or return "port $client{port} did not answer ($!)";
 $client{ip}=$client{sock}->sockhost;
 return defined($d->{magic}) ? &client_talk($d->{magic}) : "";
}

# Sends $bytes and gives the reply as $take reads it.
sub client_talk {
 my ($bytes,$take)=@_;
 my $sock=$client{sock} or return "not connected";
 while(length($bytes)) {
  my $n=syswrite($sock,$bytes);
  return "connection lost" if(!$n);
  substr($bytes,0,$n)="";
 }
 return "" if(!$take);
 my $deadline=time()+$CLIENT_PATIENCE;
 while(1) {
  my $answer=$take->(\$client{rx});
  return $answer if(defined($answer));
  my $left=$deadline-time();
  return "no answer" if($left <= 0 || !IO::Select->new($sock)->can_read($left));
  my $n=sysread($sock,$client{rx},65536,length($client{rx}));
  return "connection lost" if(!$n);
 }
}

# Leaves as the client does and waits until the daemon has let it go. ""
# or why it has not. Without a client it does nothing: finish() calls it on
# every way out, before the settings come back.
sub client_shut {
 my $d=$client{door} or return "";
 my $sock=$client{sock};
 if($sock) {
  if(defined($d->{bye})) {
   &client_talk($d->{frame}->($d->{bye}));
   # Its answer, or the daemon closing the connection.
   IO::Select->new($sock)->can_read($CLIENT_PATIENCE);
  }
  close($sock);
  delete $client{sock};
 }
 my $own=0;
 for(my $try=0;$try<40;$try++) {
  ($own)=&clients_connected();
  last if(!$own);
  sleep(0.25);
 }
 %client=();
 # Resolve's session is over before its black is drawn.
 sleep(1.0) if($d->{dials_in});
 return $own ? "still connected" : "";
}

# Who the daemon says is connected: (1 when this script's client is, the
# name of another one or "").
sub clients_connected {
 my ($code,$info)=&http_json("GET","/api/info");
 return (0,"") if($code != 200);
 my $cal=$info->{calibration} || {};
 my $d=$client{door} || {};
 my ($own,@other)=(0);
 # On the pattern ports, and the one the Pi itself connects to.
 foreach my $s (@{$cal->{sessions} || []}) {
  if(!$own && !$d->{dials_in} && ($s->{ip} // "") eq ($client{ip} // "") && ($s->{port} // "") eq ($client{port} // "")) { $own=1; }
  else { push(@other,$s->{software} || "Calibration software"); }
 }
 my $out=$cal->{dialed} || {};
 if($out->{software}) {
  if($d->{dials_in} && $out->{software} eq $d->{software} && $out->{ip} eq $client{ip}) { $own=1; }
  else { push(@other,$out->{software}); }
 }
 return ($own,$other[0] // "");
}

# Another resolution for the step that needs one: (config,label) or
# (undef,why not). Of the usual ones the display lists, the one nearest in
# refresh rate, one with no higher pixel clock first.
sub client_other_mode {
 my $idx=$state{mode_idx} // "";
 my ($code,$modes)=&http_json("GET","/api/modes");
 my @modes=grep { ref($_) eq "HASH" && ($_->{resolution} // "")=~/^\d+x\d+\z/ } (ref($modes) eq "ARRAY" ? @$modes : ());
 my ($now)=grep { "$_->{idx}" eq $idx } @modes;
 return (undef,"the output's own mode is not in the display's list") if(!$now);
 my @other;
 foreach my $res (grep { $_ ne $now->{resolution} } qw(1920x1080 1280x720 3840x2160)) {
  push(@other,sort { abs($a->{refresh}-$now->{refresh}) <=> abs($b->{refresh}-$now->{refresh}) } grep { $_->{resolution} eq $res } @modes);
 }
 my ($pick)=((grep { $_->{clock} <= $now->{clock} } @other),@other);
 return (undef,"the display lists no other resolution") if(!$pick);
 # From here on the resolution is one of the settings to put back.
 $restore{mode_idx}=$idx;
 return ({mode_idx=>"$pick->{idx}"},$pick->{resolution});
}

sub client_link {
 my $entry=shift;
 my %reg=&hdmi_regs();
 my ($dc,$bpc,$csc,$unity)=&link_depth_csc(\%reg);
 my $avi=&avi_on_wire(&infoframes());
 my @why;
 push(@why,"HDMI registers not readable") if(!defined($dc) || !defined($csc));
 push(@why,"AVI slot 2: $avi->{why}; kernel log: $avi->{log_why}") if($avi->{unread});
 my @b=@{$avi->{bytes}};
 my $range=$avi->{slot_off} ? "without an AVI infoframe" : $avi->{bad} ne "" ? "with $avi->{bad}" : @b < 7 ? "unknown" :
           ((($b[4]>>5)&3) != 0) ? "not RGB" : ("Default","LIMITED","FULL","Reserved")[($b[6]>>2)&3];
 $entry->{link}={ format=>"RGB", bpc=>$bpc, csc=>(!defined($csc) ? "unread" : $unity ? "unity" : "range") };
 return { depth=>$bpc, range=>$range, csc=>$unity, why=>join("; ",@why), tag=>&avi_source_tag($avi->{source}) };
}

# A uniform area as "r g b", another as the range of each channel, or what
# is wrong with the scanout; "" and why when it cannot be read.
sub client_scan {
 my $plane=&scanout(@_);
 return &scan_unread($plane) ? ("","pgen_scanout: $plane->{error}") : ("no readback ($plane->{error})","") if(!$plane->{area});
 return (join(" ",map { $_->[0] == $_->[1] ? $_->[0] : "$_->[0]-$_->[1]" } @{$plane->{area}}),"");
}

# One client's walk: its output first, as for a mode, then its steps.
sub client_walk {
 my ($walk,$entry,$deep)=@_;
 my $steps=scalar(@{$walk->{steps}});
 my $end=$state{step}+1+$steps;
 $entry->{status}="running";
 $state{current}="$entry->{group} $entry->{label}";
 $entry->{depth}="8" if(!$deep);
 $state{message}="Switching to SDR for $entry->{label}.";
 &write_state();
 my ($code,$conf)=&http_json("GET","/api/config");
 if($walk->{not_with} && grep { ($conf->{$_} // "")=~$walk->{not_with}{$_} } keys %{$walk->{not_with}}) {
  @$entry{qw(status note)}=("skip",$walk->{not_with_text});
  $state{step}=$end;
  return;
 }
 my ($err,$refusal)=&apply_config($walk->{config});
 $state{step}++;
 if($refusal || $err) {
  @$entry{qw(status note)}=$refusal ? ("skip","Not possible here: $refusal") : ("fail",$err);
  $entry->{refused}=1 if($refusal);
  $state{step}=$end;
  return;
 }
 my $out=PGSelfTestClients::run_walk($walk,{
  size=>sub { my ($w,$h,$plane)=&screen_size(); return ($w,$h,&scan_unread($plane) ? "pgen_scanout: $plane->{error}" : ""); },
  open=>\&client_open, talk=>\&client_talk, shut=>\&client_shut,
  apply=>\&apply_config, other_mode=>\&client_other_mode,
  clear=>sub { &http("POST","/api/pattern",'{"name":"stop"}'); },
  link=>sub { return &client_link($entry); }, scan=>\&client_scan,
  conf=>sub { return $conf->{$_[0]}; }, pause=>sub { sleep($_[0]); },
  check=>sub { add_check($entry,@_); },
  step=>sub {
   my $name=shift;
   return "cancelled" if(&cancelled());
   my (undef,$other)=&clients_connected();
   return $other if($other ne "");
   $state{step}++;
   $state{message}="$entry->{label}: $name.";
   &write_state();
   return "";
  },
 },$deep);
 $state{step}=$end;
 # One that came during the last step: no step after it has looked.
 $out->{stopped}=(&clients_connected())[1] if($out->{stopped} eq "");
 &finish("cancelled","The self-test was stopped. Your signal settings are back.") if($out->{stopped} eq "cancelled");
 &finish("error","$out->{stopped} connected during the test, so the self-test stopped and gave the output back.") if($out->{stopped} ne "");
 my @note;
 push(@note,"8 bit only: this output does not carry 10-bit RGB.") if(@{$out->{left_out}});
 push(@note,"No other resolution was tested: $out->{no_mode}.") if($out->{no_mode});
 push(@note,"Not everything could be read back ($out->{unread}).") if($out->{unread} ne "");
 $entry->{note}=join(" ",$walk->{way}.(@note ? "." : ""),@note);
 $entry->{status}=($entry->{passed} != $entry->{total}) ? "fail" : ($out->{unread} ne "" || !$entry->{total}) ? "skip" : "pass";
}

my $finishing=0;
sub finish {
 my ($final,$message)=@_;
 return if($finishing++);
 # The client of a walk leaves first, so the settings go back with nobody
 # connected. An error in here or inside the restore must still leave a
 # final state behind.
 eval { &client_shut(); };
 my $err=eval { &restore_user_state() };
 $err=$@ ? "internal error: $@" : ($err || "");
 $message.=" Restoring the settings failed: $err" if($err);
 $state{state}=$final;
 $state{message}=$message;
 $state{current}="";
 $state{finished}=int(time());
 &write_state();
 unlink($cancel_file);
 exit(0);
}

$SIG{TERM}=sub { &finish("cancelled","The self-test was stopped."); };
# A closed connection must not kill the script before it restores settings;
# an unexpected error still ends in finish() and the restore.
$SIG{PIPE}="IGNORE";
$SIG{__DIE__}=sub { return if($^S || $finishing); &finish("error","The self-test stopped on an internal error: ".join("",@_)); };

# Nothing is switched yet: a run no one could follow does not start.
exit(1) if(!&write_state());
if(!&hdmi_connected()) {
 $state{state}="error"; $state{message}="No display is connected. Connect a display and run the self-test again.";
 $state{finished}=int(time()); &write_state(); exit(0);
}
if(my $sw=&calibration_busy()) {
 $state{state}="error"; $state{message}="$sw is connected. The self-test does not take over an active calibration session.";
 $state{finished}=int(time()); &write_state(); exit(0);
}
if(!&save_user_state()) {
 $state{state}="error"; $state{message}="The current signal settings could not be read, so the self-test did not start.";
 $state{finished}=int(time()); &write_state(); exit(0);
}

my $failed=0;
my $skipped=0;
my $refused=0;
# Modes that test the switch back from HDR without HDR before them.
my $no_hdr=0;
# A DRM infoframe was read on the output the last switch left (0 when none
# was read or the switch failed; a refused switch leaves the output, and
# this, as it was).
my $hdr_read=0;
# Of the skipped: modes whose codes were read back bit-exact, where only an
# infoframe or the scanned-out mode could not be read.
my $codes_exact=0;
for(my $n=0;$n<@scenarios;$n++) {
 my $sc=$scenarios[$n];
 my $entry=$state{scenarios}[$n];
 &finish("cancelled","The self-test was stopped. Your signal settings are back.") if(&cancelled());
 if(my $sw=&calibration_busy()) {
  &finish("error","$sw connected during the test, so the self-test stopped and gave the output back.");
 }
 if($sc->{after_hdr} && !$hdr_read) {
  $entry->{status}="skip"; $entry->{no_hdr_before}=1; $no_hdr++;
  $entry->{note}="Not run: no HDR infoframe was read right before it.";
  $state{step}+=1+&window_count($sc);
  &write_state();
  next;
 }
 $entry->{status}="running";
 $state{current}="$sc->{group} $sc->{label}";
 $state{message}="Switching to $sc->{group} $sc->{label}, ".($sc->{depth})."-bit.";
 &write_state();

 my ($err,$refusal)=&apply_config($sc->{config});
 $state{step}++;
 $hdr_read=0 if(!$refusal);
 if($refusal) {
  $entry->{status}="skip"; $entry->{refused}=1; $entry->{note}="Not possible here: $refusal"; $refused++;
  $state{step}+=&window_count($sc);
  &write_state();
  next;
 }
 # Without a display every further switch would fail the same way after a
 # long wait; stop and say why.
 if($err && !&hdmi_connected()) {
  $entry->{status}="fail"; $entry->{note}=$err;
  &finish("error","The display was disconnected during the test, so it stopped. Connect a display and run it again.");
 }
 if($err) {
  $entry->{status}="fail"; $entry->{note}=$err; $failed++;
  $state{step}+=&window_count($sc);
  &write_state();
  next;
 }
 my ($w,$h,$fb)=&screen_size();
 if(($fb->{error} || "") eq "no-plane") {
  $entry->{status}="fail"; $entry->{note}="Nothing is being scanned out after the mode switch."; $failed++;
  $state{step}+=&window_count($sc);
  &write_state();
  next;
 }
 # A probe that cannot map the plane's buffer or did not answer says
 # nothing about the scanout: the signalling below is still checked, the
 # codes are not verifiable. On the Pi 5's 64-bit kernel a pgen_scanout
 # without a 64-bit off_t cannot map the buffer (ERR mmap: DRM's mmap
 # offsets start at 4 GiB there).
 # A plane it maps but cannot decode is another matter: pgen_scanout reads
 # linear XRGB/XBGR 8888 and 2101010 (pgen_scanout.c), what the renderer
 # scans out, so a tiled buffer, another pixel format, a plane smaller than
 # the probe's window or an answer without codes is a change in what goes
 # to the cable, and the mode fails.
 my $fb_error=$fb->{area} ? "" : ($fb->{error} || "no-area");
 my $fb_unreadable=($fb_error ne "") ? "pgen_scanout: $fb_error" : "";
 my %fb_layout_note=(
  "tiled"=>"The scanned-out framebuffer is tiled, which the probe cannot read, so the codes on the cable cannot be checked.",
  "unsupported-format"=>"The scanned-out framebuffer has a pixel format the probe does not read (".($fb->{format} || "?")."), so the codes on the cable cannot be checked.",
  "region-outside"=>"The scanned-out framebuffer (".($fb->{width} || 0)."x".($fb->{height} || 0).") is smaller than the probe's window, so the codes on the cable cannot be checked.",
  "no-area"=>"The probe found the scanned-out framebuffer but returned no codes for it, so the codes on the cable cannot be checked.",
 );
 my $fb_layout=(!$fb->{probe} && $fb_layout_note{$fb_error}) ? $fb_layout_note{$fb_error} : "";

 # Link state.
 my $format=&link_format_for($sc);
 my %reg=&hdmi_regs();
 my ($dc,$bpc,$csc,$csc_unity)=&link_depth_csc(\%reg);
 my $prop=&quant_range_prop();
 my $if=&infoframes();
 my $sent=&avi_on_wire($if);
 my @avi=@{$sent->{bytes}};
 my ($avi_slot_off,$avi_source,$avi_bad,$avi_why,$avi_log_why,$avi_unread)=@$sent{qw(slot_off source bad why log_why unread)};
 my $avi_tag=&avi_source_tag($avi_source);
 my %fmt_name=(0=>"RGB",1=>"YCbCr 4:2:2",2=>"YCbCr 4:4:4");
 my $avi_format=@avi > 4 ? ($fmt_name{($avi[4]>>5)&3} || "?") : "";
 my $avi_q=@avi > 6 ? (($avi[6]>>2)&3) : -1;
 $entry->{link}={ bpc=>$bpc, format=>$format, csc=>(!defined($csc) ? "unread" : $csc_unity ? "unity" : "range"), prop=>$prop,
                  avi=>join(" ",map { sprintf("%02x",$_) } @avi[0..($#avi < 7 ? $#avi : 7)]), drm=>$if->{drm}, width=>$w, height=>$h };
 $entry->{link}{avi_source}=$avi_source if($avi_source ne "");
 $entry->{link}{readback}=$fb_unreadable if($fb_unreadable ne "");
 # Recorded, not judged: the plane scanned out at the switch (link.fb is the
 # last window's), and the depth the renderer asked the kernel for next to
 # the one the kernel chose (debugfs state, kernels from 6.x: the Pi 5).
 # A link depth that fails then names its side (issue #45).
 $entry->{link}{fb_switch}=$fb->{format} if($fb->{format});
 my $kms=PGSelfTestCheck::hdmi_link_from_state(&dri_state());
 $entry->{link}{kms}=$kms if($kms && grep { $_ ne "connector" } keys %$kms);

 if($avi_slot_off) {
  add_check($entry,"AVI infoframe$avi_tag",$format,"not sent (slot 2 off)",0);
 } elsif($avi_bad ne "") {
  add_check($entry,"AVI infoframe$avi_tag",$format,$avi_bad,0);
 } elsif($avi_unread) {
  add_check($entry,"AVI infoframe",$format,"not verified (slot 2: $avi_why; kernel log: $avi_log_why)",0,1);
  $entry->{unverified}=1;
 } else {
  add_check($entry,"AVI colour format$avi_tag",$format,$avi_format || "none",$avi_format eq $format);
 }
 if(!$avi_unread && !$avi_slot_off && $avi_bad eq "" && $format eq "RGB") {
  my $want_q=(($sc->{range} || "") eq "FULL") ? 2 : 1;
  add_check($entry,"AVI quantisation$avi_tag",$want_q == 2 ? "Full" : "Limited",$avi_q == 2 ? "Full" : $avi_q == 1 ? "Limited" : "Default",$avi_q == $want_q);
 } elsif(!$avi_unread && !$avi_slot_off && $avi_bad eq "" && $format=~/^YCbCr/ && @avi > 8) {
  # YQ (PB5 bits 7..6): 0 Limited, 1 Full
  my $want_yq=(($sc->{range} || "") eq "FULL") ? 1 : 0;
  my $avi_yq=($avi[8]>>6)&3;
  add_check($entry,"AVI YCC quantisation$avi_tag",$want_yq ? "Full" : "Limited",$avi_yq == 1 ? "Full" : $avi_yq == 0 ? "Limited" : "Reserved",$avi_yq == $want_yq);
 }
 if($format ne "YCbCr 4:2:2") {
  my $want_bpc=$sc->{depth} > 10 ? 10 : $sc->{depth};
  if(!defined($dc)) {
   add_check($entry,"Link depth","$want_bpc-bit","not verified (HDMI registers not readable)",0,1);
   $entry->{unverified}=1;
  } else {
   add_check($entry,"Link depth","$want_bpc-bit",$bpc ? "$bpc-bit" : "unknown",$bpc == $want_bpc);
  }
 }
 # HDR metadata from the packet gate (bit 7), so a frame left over from an
 # earlier HDR mode cannot pass SDR; the kernel log when the register is
 # unreadable. A kernel without "DRM IF:" log lines (Bookworm, Pi 5) gives
 # no fallback there: without the register the check is not verified. The
 # DRM frame's bytes (HDR metadata fields) always come from packet RAM slot 7.
 my $pkt=$reg{"HDMI_RAM_PACKET_CONFIG"};
 # The slot bit counts only with the global VC4_HDMI_RAM_PACKET_ENABLE (bit
 # 16) on: vc4 needs it to store a packet (vc4_hdmi_write_infoframe WARN);
 # not read back at the cable.
 my $drm_on=defined($pkt) ? ((($pkt & 0x10000) && ($pkt & 0x80)) ? 1 : 0) : $if->{drm};
 my $drm_log_unread=($if->{unread} || !$if->{count}) ? 1 : 0;
 my $drm_tag=defined($pkt) ? "" : " (from the kernel log, not the packet gate)";
 if(!defined($pkt) && $drm_log_unread) {
  add_check($entry,"HDR metadata",$sc->{drm} ? "DRM infoframe" : "none","not verified (packet gate not readable, ".($if->{unread} ? "kernel log not readable" : "no infoframes in the kernel log").")",0,1);
  $entry->{unverified}=1;
 } elsif($sc->{drm}) {
  add_check($entry,"HDR metadata$drm_tag","DRM infoframe",$drm_on ? "DRM infoframe" : "none",$drm_on);
  $hdr_read=$drm_on ? 1 : 0;
 } else {
  add_check($entry,"HDR metadata$drm_tag","none",$drm_on ? "DRM infoframe" : "none",!$drm_on);
 }
 # Dolby Vision is signalled by the vendor infoframe, not the pixels: LLDV
 # by the Dolby VSIF (OUI 00:D0:46), standard DV by the HDMI 1.4b VSIF
 # (OUI 00:0C:03) with the DV length 0x18 (as PGenerator 1.6) or, with a
 # dv_vsif_form 2 left from before 2026-11-25 and the patched vc4.ko, by
 # the Dolby VSIF without Low_Latency (PB4 0x02). Outside DV neither may
 # be sent.
 my $want_dv=(($sc->{config}{signal_mode} || "") eq "dv") ? ((($sc->{config}{dv_transport} || "") eq "standard") ? "Standard DV VSIF" : "Dolby VSIF") : "none";
 my $vsif=&vendor_infoframe();
 my $dv_kind=$vsif->{kind};
 # The conf after the switch holds the values the renderer was given: the
 # DV VSIF form, the AVI colorimetry and VIC, the DRM metadata fields; its
 # colorimetry also names the matrix the Y'CbCr colour windows are
 # expected with.
 my ($ccode,$conf)=&http_json("GET","/api/config");
 $conf={} if($ccode != 200 || ref($conf) ne "HASH");
 if($dv_kind eq "unreadable") {
  # No packet data: neither DV on nor DV off is proven.
  add_check($entry,"Dolby Vision signalling",$want_dv,"not verified (".$vsif->{label}.")",0,1);
  $entry->{unverified}=1;
 } else {
  my $got_dv=$vsif->{label};
  # LLDV with the HDMI 1.4b OUI while the conf holds dv_vsif_h14b=1 (as a
  # number, as the renderer reads it with atof): the
  # Bookworm renderer's opt-in override, not the reference (PGenerator 1.6
  # sends the Dolby VSIF in LLDV). It fails, and the row names the override;
  # without the key the bytes are described as read.
  $got_dv="HDMI 1.4b VSIF in Low-Latency DV (the dv_vsif_h14b=1 override; PGenerator 1.6 sends the Dolby VSIF)"
   if($want_dv eq "Dolby VSIF" && ($vsif->{oui} // "") eq "00:0c:03" && ($conf->{dv_vsif_h14b} // "")=~/^\s*\+?0*1(?:\.0*)?\s*$/);
  add_check($entry,"Dolby Vision signalling",$want_dv,$got_dv,$dv_kind eq $want_dv);
 }
 &dv_vsif_form_check($entry,$sc,$conf,$vsif,scalar(&vc4_dv_vsif_forms())) if(($sc->{config}{signal_mode} || "") eq "dv");
 $sc->{matrix}=%$conf ? PGSelfTestCheck::ycc_matrix_for(@{PGSelfTestCheck::avi_colorimetry_expect($sc->{config}{signal_mode},$format,$conf->{colorimetry},$sc->{config}{dv_transport})},$h) : "";
 &infoframe_checks($entry,$sc,$format,$conf,\@avi,&dri_state(),$sc->{drm} ? &sudo_cmd("HDMI_PACKET",7) : "");

 # A framebuffer the probe cannot decode fails as a check of its own, so the
 # score, the detail table and the copied report name it.
 if($fb_layout ne "") {
  my %fb_got=("tiled"=>"tiled","unsupported-format"=>"pixel format ".($fb->{format} || "?"),
              "region-outside"=>($fb->{width} || 0)."x".($fb->{height} || 0)." plane","no-area"=>"no codes");
  add_check($entry,"Framebuffer readback","linear RGB",$fb_got{$fb_error} || $fb_error,0);
 }
 # Scanout = wire only while the range CSC is unity (YCbCr, RGB Full, RGB
 # Limited on the patched vc4) and the probe can read the framebuffer.
 # Otherwise the codes are not provable here.
 my $provable=($csc_unity && $fb_unreadable eq "") ? 1 : 0;
 if(!$provable) {
  $entry->{note}=($fb_layout ne "") ? $fb_layout
                : !defined($csc) ? "The HDMI registers could not be read, so the codes on the cable cannot be proven in this mode."
                : !$csc_unity ? "The vc4 range CSC is active after the framebuffer, so the codes on the cable cannot be read back in this mode."
                : "The framebuffer could not be read back ($fb_unreadable), so the codes are not verified.";
  $state{step}+=&window_count($sc);
 }
 my $range=($format eq "RGB") ? ($sc->{source_range} || $sc->{range} || "LIMITED") : "";
 my @windows=();
 push(@windows,map { [10,1023,$_] } @{$sc->{codes} || []}) if($provable);
 push(@windows,map { [8,255,$_] } @{$sc->{codes8} || []}) if($provable);
 push(@windows,map { [10,4095,$_] } @{$sc->{codes12} || []}) if($provable && !$sc->{tunnel});
 # The checks so far and one per window: the score's denominator while the
 # windows run (add_check).
 $entry->{planned}=$entry->{total}+scalar(@windows);
 my $fb_format="";
 foreach my $win (@windows) {
  &finish("cancelled","The self-test was stopped. Your signal settings are back.") if(&cancelled());
  my ($bits,$max,$code)=@$win;
  my ($label,$r,$g,$b)=@$code;
  my $black=($range eq "FULL") ? 0 : ($max == 4095 ? 256 : $bits == 10 ? 64 : 16);
  my $expect=&expected_fb($sc,$format,$bits,$r,$g,$b,$max);
  if(!$expect) {
   # A Y'CbCr colour with no matrix the AVI names (opRGB, DCI-P3).
   add_check($entry,$label,"a matrix named by the AVI","not drawn (colorimetry names none)",0,1);
   $state{step}++;
   next;
  }
  $state{message}="$sc->{group} $sc->{label}: drawing $label.";
  &write_state();
  if($sc->{tunnel} && $bits == 10) {
   # Standard DV patterns are BITS=8 with 12-bit source codes, as the WebUI
   # and Calman send them: BITS=10 would switch the renderer to its 10-bit
   # surface, which rescales the packed tunnel bytes.
   my @s=map { $_ << 2 } ($r,$g,$b,$black);
   &write_pattern(8,4095,$range,"$s[0],$s[1],$s[2]","$s[3],$s[3],$s[3]",$w,$h);
  } else {
   &write_pattern($bits,$max,$range,"$r,$g,$b","$black,$black,$black",$w,$h);
  }
  my ($got,$ok,$plane)=("",0,{});
  # The first frame after a switch can still be the previous one.
  for(my $try=0;$try<6 && !$ok;$try++) {
   sleep($try ? 0.5 : 0.7);
   $plane=&scanout(int($w/2)-32,int($h/2)-32,64,64);
   next if(!$plane->{area});
   my @a=@{$plane->{area}};
   my $uniform=($a[0][0] == $a[0][1] && $a[1][0] == $a[1][1] && $a[2][0] == $a[2][1]);
   $got=$uniform ? "$a[0][0] $a[1][0] $a[2][0]" : "$a[0][0]-$a[0][1] $a[1][0]-$a[1][1] $a[2][0]-$a[2][1]";
   $ok=$uniform && $a[0][0] == $expect->[0] && $a[1][0] == $expect->[1] && $a[2][0] == $expect->[2];
  }
  my $kind=($bits == 8 && $sc->{depth} >= 10) ? " (8-bit pattern)" : "";
  # No try for this window returned codes, and the last one could not map
  # the plane or did not answer (a sudo timeout under load): as at the
  # first probe, not verified. Codes from an earlier try decide the window
  # (a wrong code is never hidden by a later timeout); no plane, or a plane
  # the probe cannot decode, still fails below.
  if($got eq "" && &scan_unread($plane)) {
   add_check($entry,$label.$kind,join(" ",@$expect),"not verified (pgen_scanout: $plane->{error})",0,1);
   $entry->{unverified}=1;
   $entry->{window_unread}="pgen_scanout: $plane->{error}";
   $state{step}++;
   &write_state();
   next;
  }
  $got="no readback (".($plane->{error} || "unknown").")" if($got eq "");
  $fb_format=$plane->{format} || $fb_format;
  # The window's source code, for the WebUI swatch strip.
 add_check($entry,$label.$kind,join(" ",@$expect),$got,$ok,0,
           { r=>$r, g=>$g, b=>$b, max=>$max, full=>($range eq "FULL" ? 1 : 0), bits=>$bits });
  $state{step}++;
  &write_state();
 }
 $entry->{link}{fb}=$fb_format || ($fb->{format} || "");
 if(!$provable) {
  $entry->{status}=($entry->{passed} == $entry->{total} && $fb_layout eq "") ? "skip" : "fail";
  $skipped++ if($entry->{status} eq "skip");
 } else {
  $entry->{status}=($entry->{passed} == $entry->{total}) ? "pass" : "fail";
  # Codes fine but the infoframe could not be read: not a pass.
  if($entry->{status} eq "pass" && $entry->{unverified}) {
   $entry->{status}="skip";
   $entry->{note}=$entry->{window_unread} ? "Some windows could not be read back ($entry->{window_unread}), so this mode is not fully verified."
                 : "An infoframe or the scanned-out mode could not be read, so this mode is not fully verified.";
   $skipped++;
   # Bit-exact codes: every window read back and matched.
   $codes_exact++ if(!$entry->{window_unread} && grep { $_->{swatch} } @{$entry->{checks}});
  }
 }
 $failed++ if($entry->{status} eq "fail");
 &write_state();
}

# The client connections, in SDR RGB: 10 bit where the modes had it.
my $deep=(grep { $_->{refused} && $_->{id} eq "sdr_rgb_lim_10" } @{$state{scenarios}}) ? 0 : 1;
my @clients=@{$state{scenarios}}[scalar(@scenarios)..$#{$state{scenarios}}];
for(my $n=0;$n<@walks;$n++) {
 &finish("cancelled","The self-test was stopped. Your signal settings are back.") if(&cancelled());
 if(my $sw=&calibration_busy()) {
  &finish("error","$sw connected during the test, so the self-test stopped and gave the output back.");
 }
 &client_walk($walks[$n],$clients[$n],$deep);
 if($clients[$n]{status} eq "fail" && !&hdmi_connected()) {
  &finish("error","The display was disconnected during the test, so it stopped. Connect a display and run it again.");
 }
 &write_state();
}
my %walked;
$walked{$_->{status}}++ foreach(@clients);
sub connections { my $n=shift; return "$n client ".($n == 1 ? "connection" : "connections"); }

my $total=scalar(@scenarios);
if($failed || $walked{fail}) {
 &finish("failed",join(" ",($failed ? "$failed of $total modes did not match." : ()),
                           ($walked{fail} ? "$walked{fail} of ".&connections(scalar(@clients))." did not match." : ()))." Your signal settings are back.");
}
# "passed" says something was proven: with no mode bit-exact (every one
# refused by the link or the display, or not readable) the run proved
# nothing, which is not a pass. The WebUI titles it "No mode could be fully
# verified"; the message gives the reasons.
# The modes that are not a pass, by reason, in the same words for both.
my $unread=$skipped-$codes_exact;
my $refused_text=$refused ? "$refused ".($refused == 1 ? "mode is" : "modes are")." not possible with this display and resolution." : "";
my $exact_text=$codes_exact ? "$codes_exact ".($codes_exact == 1 ? "mode has" : "modes have")." bit-exact codes, but an infoframe or the scanned-out mode could not be read." : "";
my $unread_text=($unread > 0) ? "$unread ".($unread == 1 ? "mode" : "modes")." could not be read back." : "";
my $clients_text=join(" ",($walked{pass} ? &connections($walked{pass})." drew the codes ".($walked{pass} == 1 ? "it was" : "they were")." sent." : ()),
                      ($walked{skip} ? &connections($walked{skip})." could not be tested." : ()));
my $no_hdr_text=$no_hdr ? "$no_hdr ".($no_hdr == 1 ? "mode was" : "modes were")." not run: no HDR infoframe was read right before ".($no_hdr == 1 ? "it" : "them").", so the switch back from HDR is not tested." : "";
if(!grep { ($_->{status} || "") eq "pass" } @{$state{scenarios}}[0..$#scenarios]) {
 my @why=grep { $_ ne "" } ($refused_text,$exact_text,$unread_text,$no_hdr_text,$clients_text);
 push(@why,"No mode could be verified.") if(!@why);
 # Only when refusals left nothing to run: a mode that ran but could not be
 # read (a Pi 5 logs no AVI) would end the same way in the Full Test. The
 # Quick Check has an 8-bit and a 4:2:2 mode itself, so name the Full
 # Test's own.
 push(@why,"The Full Test also has SDR in 8-bit RGB and in YCbCr 4:2:2.") if($set eq "quick" && $refused && !$skipped);
 &finish("unverified",join(" ",@why)." Your signal settings are back.");
}
&finish("passed",join(" ",(($skipped || $no_hdr) ? "All provable modes are bit-exact." : $refused ? "Every possible mode is bit-exact." : "Every mode is bit-exact."),
                          grep { $_ ne "" } ($exact_text,$unread_text,$refused_text,$no_hdr_text,$clients_text))." Your signal settings are back.");
