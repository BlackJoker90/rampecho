package PGPiTPGImages;

# PiTPG protocol 2.4.6 image browser, built-in check patterns, video clip
# listing and Ted's Calibration Disk path/set resolution.
#
# Behaviour matches Light Illusion's pitpgd 2.4.6 (static analysis of
# images_list, resolve, ted_match, checks_make, player_is_clip_name):
#  - Folder/file paths start with "images" (case-insensitive) and forbid "..".
#  - Root "images" lists user images, the three PiTPG check patterns, the two
#    PiTPG HDR Steps patterns, and user video clips (with ".png" appended so
#    ColourSpace's image picker lists them).
#  - "images/Ted Lightspace CMS Calibration Disk/..." maps to a local Ted's
#    pack directory on the Pi when present, with "(00) Preview.png" ->
#    "<dir>/preview/Preview.png" and automatic PiTPG-sets resolution/bit-depth
#    matching (1920x1080 / 3840x2160, 8bit / 16bit).
#  - The three check patterns (Chroma Check, Pixel Check, Bit Depth Check) are
#    rendered in pure Perl at exact 8-bit or 10-bit wire codes.
#
# Pure Perl, no daemon globals: unit-tested directly under prove.

use strict;
use warnings;
use Exporter qw(import);

our @EXPORT_OK=qw(
 $TED_FOLDER @CHECK_NAMES @HDR_STEPS_NAMES @DIAG_PATTERN_NAMES @IMAGE_EXTS @CLIP_EXTS @TED_DEFAULT_DIRS
 find_ted_root resolve_path ted_match_path list_folder
 check_pattern_name hdr_steps_kind diag_pattern_name is_image_name is_clip_name clip_resolve
 render_check_pattern probe_image_file ted_16bit_replicate_buf
);

our $TED_FOLDER="Ted Lightspace CMS Calibration Disk";
our @CHECK_NAMES=(
 "PiTPG Chroma Check.png",
 "PiTPG Pixel Check.png",
 "PiTPG Bit Depth Check.png",
);
our @HDR_STEPS_NAMES=(
 "PiTPG HDR Steps.png",
 "PiTPG HDR Steps Metadata Cycle.png",
);
our %DIAG_PATTERN_MAP=(
 "Rampecho Black Clipping.png"                 => "black_clipping",
 "Rampecho Overscan.png"                       => "overscan",
 "Rampecho Range Check.png"                    => "range_check",
 "Rampecho White Clipping.png"                 => "white_clipping",
 "Rampecho G1 Alignment.png"                   => "g1_alignment",
 "Rampecho G1 ANSI Checkerboard 4x4.png"       => "g1_checker_4n",
 "Rampecho G1 ANSI Checkerboard 4x4 Inverted.png" => "g1_checker_4i",
 "Rampecho G1 ANSI Checkerboard 5x5.png"       => "g1_checker_5n",
 "Rampecho G1 ANSI Checkerboard 5x5 Inverted.png" => "g1_checker_5i",
 "Rampecho G1 Basic Alignment.png"             => "g1_basic_alignment",
 "Rampecho G1 Brightness.png"                  => "g1_brightness",
 "Rampecho G1 Color Bars.png"                  => "g1_color_bars",
 "Rampecho G1 Contrast.png"                    => "g1_contrast",
 "Rampecho G1 Granger Rainbow.png"             => "g1_granger",
 "Rampecho G1 Grayscale Steps 21.png"          => "g1_stair21",
 "Rampecho G1 Grayscale Steps 51.png"          => "g1_stair51",
 "Rampecho G1 Horizontal Ramp.png"             => "g1_ramp",
 "Rampecho G1 Screen Saver.png"                => "g1_screensaver",
 "Rampecho G1 Sharpness.png"                   => "g1_sharpness",
 "Rampecho G1 Skin Tones.png"                  => "g1_skintones",
 "Rampecho G1 SMPTE Bars.png"                  => "g1_smpte",
 "Rampecho G1 Tint.png"                        => "g1_tint",
 "Rampecho G1 Warm-Up.png"                     => "g1_warmup",
);
our @DIAG_PATTERN_NAMES=sort { $a cmp $b } keys %DIAG_PATTERN_MAP;
our @IMAGE_EXTS=qw(.tga .png .jpg .jpeg .tif .tiff);
our @CLIP_EXTS=qw(.mp4 .mkv .mov .m4v .ts .m2ts .mts .webm);
our @TED_DEFAULT_DIRS=(
 "/var/lib/PGenerator/ted-pack",
 "/usr/share/pitpg/ted-pack",
 "/var/lib/PGenerator/images/Ted Lightspace CMS Calibration Disk",
);

my %CHECK_SET=map { ($_ => 1) } @CHECK_NAMES;
my %IMAGE_EXT_SET=map { ($_ => 1) } @IMAGE_EXTS;
my %CLIP_EXT_SET=map { ($_ => 1) } @CLIP_EXTS;

sub is_image_name {
 my ($name)=@_;
 return 0 if(!defined($name) || $name eq "" || substr($name,0,1) eq ".");
 return 0 if($name!~/(\.[^.\/]+)\z/);
 return $IMAGE_EXT_SET{lc($1)} ? 1 : 0;
}

sub is_clip_name {
 my ($name)=@_;
 return 0 if(!defined($name) || $name eq "" || substr($name,0,1) eq ".");
 return 0 if($name!~/^[A-Za-z0-9 _.\-()]+\z/);
 return 0 if($name!~/(\.[^.\/]+)\z/);
 return $CLIP_EXT_SET{lc($1)} ? 1 : 0;
}

# A skeleton of empty folders must not mask a later installed pack.
# Check up to PiTPG-sets/<mode>/<group>/preview, stopping at the first
# image. Keep an unlistable folder eligible for direct file requests.
sub _has_pack_images {
 my ($dir,$levels,$seen)=@_;
 my ($dev,$ino)=stat($dir);
 return 0 if(!defined($ino) || $seen->{"$dev:$ino"});
 local $seen->{"$dev:$ino"}=1;
 return $levels < 4 if(!opendir(my $dh,$dir));
 while(my $name=readdir($dh)) {
  next if(substr($name,0,1) eq ".");
  my $path="$dir/$name";
  return 1 if(is_image_name($name) && -f $path);
  return 1 if($levels && -d $path && _has_pack_images($path,$levels-1,$seen));
 }
 return 0;
}

sub find_ted_root {
 my ($opt)=@_;
 $opt={} if(ref($opt) ne "HASH");
 if(defined($opt->{ted_root})) {
  return $opt->{ted_root} if($opt->{ted_root} ne "" && -d $opt->{ted_root});
  return "";
 }
 my $dirs=ref($opt->{ted_dirs}) eq "ARRAY" ? $opt->{ted_dirs} : \@TED_DEFAULT_DIRS;
 for my $d (@$dirs) {
  next if(!defined($d) || $d eq "" || !-d $d);
  return $d if(_has_pack_images($d,4,{}));
 }
 return "";
}

# Strip leading slashes and validate an "images" or "images/..." path.
# Returns undef on disallowed path; otherwise:
#  { path, sub, is_root, is_ted, ted_root, ted_rel }
sub resolve_path {
 my ($raw,$opt)=@_;
 $opt={} if(ref($opt) ne "HASH");
 return undef if(!defined($raw) || length($raw) > 1023 || $raw=~/[\x00-\x1f\\]/);
 (my $p=$raw)=~s{^/+}{};
 return undef if($p!~/^images(?:(\/.*))?\z/i);
 my $sub=defined($1) ? $1 : "";
 $sub=~s{^/+}{};
 $sub=~s{/+\z}{};
 if($sub ne "") {
  for my $part (split(m{/},$sub)) {
   return undef if($part eq "..");
  }
 }
 my $images_dir=defined($opt->{images_dir}) ? $opt->{images_dir} : "/var/lib/PGenerator/images";
 $images_dir=~s{/+\z}{};
 my $ted_root=find_ted_root($opt);
 my $ted_len=length($TED_FOLDER);
 my $is_ted=0;
 my $ted_rel="";
 my $path="";
 my $is_root=0;
 if(length($sub) >= $ted_len && substr($sub,0,$ted_len) eq $TED_FOLDER
    && (length($sub) == $ted_len || substr($sub,$ted_len,1) eq "/")) {
  $is_ted=1;
  $ted_rel=substr($sub,$ted_len);
  $ted_rel=~s{^/+}{};
  if($ted_root ne "") {
   (my $tr=$ted_root)=~s{/+\z}{};
   $path=($ted_rel ne "") ? "$tr/$ted_rel" : $tr;
  }
 } else {
  $is_root=($sub eq "") ? 1 : 0;
  $path=$is_root ? $images_dir : "$images_dir/$sub";
 }
 return undef if(length($path) >= 1024);
 # Preview fallback: "<dir>/Preview.png" or "<dir>/(00) Preview.png" ->
 # "<dir>/preview/Preview.png" when the direct file is absent (resolve@0x417bac).
 if($path ne "" && !-f $path && $path=~m{^(.*)/(?:\(00\)\s+)?Preview\.png\z}) {
  my $cand="$1/preview/Preview.png";
  $path=$cand if(length($cand) < 1024 && -f $cand);
 }
 return {
  path=>$path,
  sub=>$sub,
  is_root=>$is_root,
  is_ted=>$is_ted,
  ted_root=>$ted_root,
  ted_rel=>$ted_rel,
 };
}

# For a file under Ted's pack, pick the resolution and bit-depth matched PNG
# from "<ted_root>/PiTPG-sets/<3840x2160|1920x1080>-<16bit|8bit>/<stem>.png"
# when present (ted_match@0x421ac0). Returns ($path, $set_name).
sub ted_match_path {
 my ($res,$w,$h,$fb_bits)=@_;
 return ($res->{path},"") if(!$res || !$res->{is_ted} || !$res->{ted_root} || ($res->{ted_rel} // "") eq "");
 my $size=(int($w || 0) >= 3000) ? "3840x2160" : "1920x1080";
 my $depth=(int($fb_bits || 8) >= 10) ? "16bit" : "8bit";
 my $set="${size}-${depth}";
 (my $stem=$res->{ted_rel})=~s/\.[^.\/]+\z//;
 (my $tr=$res->{ted_root})=~s{/+\z}{};
 my $cand="$tr/PiTPG-sets/$set/$stem.png";
 return ($cand,$set) if(-f $cand);
 return ($res->{path},"");
}

# Returns the built-in check pattern name when $file is "images/<Check>.png",
# "" otherwise.
sub check_pattern_name {
 my ($file)=@_;
 return "" if(!defined($file));
 (my $p=$file)=~s{^/+}{};
 return "" if($p!~m{^images/([^/]+)\z}i);
 return $CHECK_SET{$1} ? $1 : "";
}

# 1 for "images/PiTPG HDR Steps.png", 2 for "images/PiTPG HDR Steps Metadata Cycle.png",
# 0 otherwise (hdrsteps_kind@0x4284e0).
sub hdr_steps_kind {
 my ($file)=@_;
 return 0 if(!defined($file));
 (my $p=$file)=~s{^/+}{};
 return 0 if($p!~m{^images/([^/]+)\z}i);
 return 1 if($1 eq "PiTPG HDR Steps.png");
 return 2 if($1 eq "PiTPG HDR Steps Metadata Cycle.png");
 return 0;
}

# Internal webui_pattern name when $file is "images/Rampecho <Chart>.png",
# "" otherwise.
sub diag_pattern_name {
 my ($file)=@_;
 return "" if(!defined($file));
 (my $p=$file)=~s{^/+}{};
 return "" if($p!~m{^images/([^/]+)\z}i);
 return $DIAG_PATTERN_MAP{$1} // "";
}

# Resolve a video clip request ("images/<clip>.<ext>.png"): strips ".png",
# checks clip extension and looks in video_dir (play_video_root only plays
# files under $video_dir). Returns ($basename, $full_path) or ().
sub clip_resolve {
 my ($file,$opt)=@_;
 $opt={} if(ref($opt) ne "HASH");
 return () if(!defined($file) || $file!~/\.png\z/i);
 (my $stripped=$file)=~s/\.png\z//i;
 $stripped=~s{^/+}{};
 return () if($stripped!~m{^images/([^/]+)\z}i);
 my $base=$1;
 return () if(!is_clip_name($base));
 my $video_dir=defined($opt->{video_dir}) ? $opt->{video_dir} : "/var/lib/PGenerator/video";
 $video_dir=~s{/+\z}{};
 return ($base,"$video_dir/$base") if($video_dir ne "" && -f "$video_dir/$base");
 return ();
}

sub _scan_dir_files {
 my ($dir,$want_clips,$seen,$out)=@_;
 return if(!defined($dir) || $dir eq "" || !-d $dir);
 return if(!opendir(my $dh,$dir));
 while(my $f=readdir($dh)) {
  next if(substr($f,0,1) eq ".");
  next if($want_clips ? !is_clip_name($f) : !is_image_name($f));
  next if(!-f "$dir/$f");
  my $name=$want_clips ? "$f.png" : $f;
  next if($seen->{$name}++);
  push(@$out,$name);
 }
 closedir($dh);
}

# ColourSpace 2541 disconnects before set_settings if any of these 13
# optional groups is empty. Expose a real built-in image in those groups.
my $empty_group_check="PiTPG Pixel Check.png";
my $optional_group=qr/\A(?:Pre Calibration Tools|Color Reproduction (?:0[1-9]|1[0-2]))\z/;

# Called only after path validation and lookup of both installed variants.
# Recheck the list so a stale request cannot override new pack contents.
sub missing_image_check {
 my ($res,$opt)=@_;
 return "" if(!$res->{is_ted} || $res->{ted_rel}!~m{^([^/]+)/+\Q$empty_group_check\E\z});
 my $group=$1;
 return "" if($group!~$optional_group);
 my $names=list_folder("images/$TED_FOLDER/$group",$opt);
 return ($names && @$names == 1 && $names->[0] eq $empty_group_check) ? $empty_group_check : "";
}

# List image/clip names for a ColourSpace images_list folder request.
# Returns \@names (ASCII sorted, matching pitpgd's cmp_names), or undef if
# $folder is not allowed.
sub list_folder {
 my ($folder,$opt)=@_;
 $opt={} if(ref($opt) ne "HASH");
 my $res=resolve_path($folder,$opt);
 return undef if(!$res);
 my (%seen,@names);
 my $add=sub {
  for my $n (@_) {
   next if($seen{$n}++);
   push(@names,$n);
  }
 };
 if($res->{path} ne "" && -d $res->{path}) {
  _scan_dir_files($res->{path},0,\%seen,\@names);
  $add->("(00) Preview.png") if(-f "$res->{path}/preview/Preview.png");
 }
 if($res->{is_root}) {
  $add->(@CHECK_NAMES);
  $add->(@HDR_STEPS_NAMES);
  $add->(@DIAG_PATTERN_NAMES);
  my $video_dir=defined($opt->{video_dir}) ? $opt->{video_dir} : "/var/lib/PGenerator/video";
  _scan_dir_files($video_dir,1,\%seen,\@names);
 }
 push(@names,$empty_group_check) if(!@names && $res->{is_ted} && $res->{ted_rel}=~$optional_group);
 @names=sort { $a cmp $b } @names;
 return \@names;
}

# Render one of the three built-in PiTPG check patterns (checks_make@0x427a80).
# $full: 1 for full range (0..255), 0 for legal/limited (16..235).
# Returns {w, h, buf, bits, (depth=>16 for 10-bit)} or undef.
sub render_check_pattern {
 my ($name,$w,$h,$full)=@_;
 $w=int($w || 0);
 $h=int($h || 0);
 return undef if(!defined($name) || $w < 64 || $h < 64);
 my $lo=$full ? 0 : 16;
 my $hi=$full ? 255 : 235;
 my $hw=$w >> 1;
 my $hh=$h >> 1;

 if($name eq "PiTPG Chroma Check.png") {
  my $m=int($h / 20);
  my $mid=($lo + $hi + 1) >> 1;
  my $c_bg=pack("CCC",$lo,$lo,$lo);
  my $c_r=pack("CCC",$hi,$lo,$lo);
  my $c_b=pack("CCC",$lo,$lo,$hi);
  my $c_p=pack("CCC",$mid,$lo,$mid);
  my $row_bg=$c_bg x $w;
  my $make_row=sub {
   my ($half,$parity)=@_;
   my $r="";
   for(my $x=0; $x < $w; $x++) {
    my $dx=($x < $hw) ? $x : ($x - $hw);
    if($dx < $m || $dx >= $hw - $m) {
     $r.=$c_bg;
    } elsif($half == 0) {
     if($x < $hw) {
      $r.=((~$x) & 1) ? $c_r : $c_b;
     } else {
      $r.=((~$parity) & 1) ? $c_r : $c_b;
     }
    } else {
     if($x < $hw) {
      $r.=((~($x ^ $parity)) & 1) ? $c_r : $c_b;
     } else {
      $r.=$c_p;
     }
    }
   }
   return $r;
  };
  my @top=($make_row->(0,0),$make_row->(0,1));
  my @bot=($make_row->(1,0),$make_row->(1,1));
  my $buf="";
  for(my $y=0; $y < $h; $y++) {
   my $dy=($y < $hh) ? $y : ($y - $hh);
   if($dy < $m || $dy >= $hh - $m) {
    $buf.=$row_bg;
   } elsif($y < $hh) {
    $buf.=$top[$y & 1];
   } else {
    $buf.=$bot[$y & 1];
   }
  }
  return {w=>$w,h=>$h,buf=>$buf,bits=>8};
 }

 if($name eq "PiTPG Pixel Check.png") {
  my $s=$h >> 3;
  my $hs=$h >> 4;
  my $c_bg=pack("CCC",$lo,$lo,$lo);
  my $c_hi=pack("CCC",$hi,$hi,$hi);
  my @boxes=(
   [2,2,0],
   [$w - 2 - $s,2,0],
   [2,$h - 2 - $s,0],
   [$w - 2 - $s,$h - 2 - $s,0],
   [int(($w - $s) / 2),($h - $s) >> 1,1],
  );
  my $row_full_hi=$c_hi x $w;
  my $row_blank=$c_hi.($c_bg x ($w - 2)).$c_hi;
  my $buf="";
  for(my $y=0; $y < $h; $y++) {
   if($y == 0 || $y == $h - 1) {
    $buf.=$row_full_hi;
    next;
   }
   my $row=$row_blank;
   for my $b (@boxes) {
    my ($bx,$by,$is_center)=@$b;
    next if($y < $by || $y >= $by + $s);
    my $seg="";
    for(my $dx=0; $dx < $s; $dx++) {
     my $x=$bx + $dx;
     my $on;
     if($is_center) {
      $on=((~($x ^ $y)) & 1);
     } elsif($dx < $hs) {
      $on=((~$x) & 1);
     } else {
      $on=((~$y) & 1);
     }
     $seg.=$on ? $c_hi : $c_bg;
    }
    substr($row,$bx * 3,$s * 3,$seg) if($bx >= 0 && $bx + $s <= $w);
   }
   # Outer 1px border always stays white (checks_make draws it last).
   substr($row,0,3,$c_hi);
   substr($row,($w - 1) * 3,3,$c_hi);
   $buf.=$row;
  }
  return {w=>$w,h=>$h,buf=>$buf,bits=>8};
 }

 if($name eq "PiTPG Bit Depth Check.png") {
  my $gap=int($h / 40);
  my $y_top0=$h >> 2;
  my $y_top1=$hh - $gap;
  my $y_bot0=$hh + $gap;
  my $y_bot1=($h * 3) >> 2;
  my $s16=sub {
   my $c=shift;
   my $v=int($c * 65535 / 1023 + 0.5);
   return pack("nnn",$v,$v,$v);
  };
  my $row_bg=$s16->($lo << 2) x $w;
  my ($row_top,$row_bot)=("","");
  for(my $x=0; $x < $w; $x++) {
   my $u=int(($x * 128) / $w);
   $row_top.=$s16->(256 + $u);
   $row_bot.=$s16->(256 + ($u & ~3));
  }
  my $buf="";
  for(my $y=0; $y < $h; $y++) {
   if($y >= $y_top0 && $y < $y_top1) {
    $buf.=$row_top;
   } elsif($y >= $y_bot0 && $y < $y_bot1) {
    $buf.=$row_bot;
   } else {
    $buf.=$row_bg;
   }
  }
  return {w=>$w,h=>$h,buf=>$buf,depth=>16,bits=>10};
 }

 return undef;
}

# Fast header probe for PNG, JPEG, TGA and TIFF: returns {w, h, bits}
# (bits=10 for 16-bit PNG/TIFF, else 8), or undef if unreadable/unsupported.
sub probe_image_file {
 my ($path)=@_;
 return undef if(!defined($path) || $path eq "" || !-f $path);
 open(my $fh,"<",$path) or return undef;
 binmode($fh);
 my $hd="";
 my $n=read($fh,$hd,64) || 0;
 if($n >= 26 && substr($hd,0,8) eq "\x89PNG\r\n\x1a\n" && substr($hd,12,4) eq "IHDR") {
  close($fh);
  my ($w,$h,$depth)=unpack("NNC",substr($hd,16,9));
  return ($w > 0 && $h > 0) ? {w=>$w,h=>$h,bits=>($depth == 16 ? 10 : 8),format=>"png"} : undef;
 }
 if($n >= 2 && substr($hd,0,2) eq "\xff\xd8") {
  seek($fh,2,0);
  while(1) {
   my $b="";
   last if((read($fh,$b,1) || 0) != 1);
   next if(ord($b) != 0xff);
   my $m="";
   do {
    last if((read($fh,$m,1) || 0) != 1);
   } while(ord($m) == 0xff);
   my $code=ord($m);
   last if($code == 0xd9 || $code == 0xda);
   next if($code == 0x01 || ($code >= 0xd0 && $code <= 0xd8));
   my $lb="";
   last if((read($fh,$lb,2) || 0) != 2);
   my $len=unpack("n",$lb);
   last if($len < 2);
   if(($code >= 0xc0 && $code <= 0xc3) || ($code >= 0xc5 && $code <= 0xc7)
      || ($code >= 0xc9 && $code <= 0xcb) || ($code >= 0xcd && $code <= 0xcf)) {
    my $sof="";
    if((read($fh,$sof,5) || 0) == 5) {
     my (undef,$h,$w)=unpack("Cnn",$sof);
     close($fh);
     return ($w > 0 && $h > 0) ? {w=>$w,h=>$h,bits=>8,format=>"jpeg"} : undef;
    }
    last;
   }
   seek($fh,$len - 2,1);
  }
  close($fh);
  return undef;
 }
 if($n >= 8 && (substr($hd,0,4) eq "II\x2a\x00" || substr($hd,0,4) eq "MM\x00\x2a")) {
  my $le=(substr($hd,0,2) eq "II") ? 1 : 0;
  my $u16=$le ? "v" : "n";
  my $u32=$le ? "V" : "N";
  my $ifd=unpack($u32,substr($hd,4,4));
  my ($w,$h,$bps)=(0,0,8);
  if(seek($fh,$ifd,0)) {
   my $cb="";
   if((read($fh,$cb,2) || 0) == 2) {
    my $cnt=unpack($u16,$cb);
    $cnt=256 if($cnt > 256);
    for(my $i=0; $i < $cnt; $i++) {
     my $ent="";
     last if((read($fh,$ent,12) || 0) != 12);
     my ($tag,$type,$num)=unpack("$u16$u16$u32",$ent);
     my $val=($type == 3 && $num == 1) ? unpack($u16,substr($ent,8,2))
           : ($type == 4 && $num == 1) ? unpack($u32,substr($ent,8,4)) : 0;
     $w=$val if($tag == 256 && $val > 0);
     $h=$val if($tag == 257 && $val > 0);
     if($tag == 258) {
      if($type == 3 && ($num == 1 || $num == 2)) {
       $bps=unpack($u16,substr($ent,8,2));
      } elsif($type == 3 && $num >= 3) {
       my $pos=tell($fh);
       my $off=unpack($u32,substr($ent,8,4));
       if(seek($fh,$off,0)) {
        my $b2="";
        $bps=unpack($u16,$b2) if((read($fh,$b2,2) || 0) == 2);
       }
       seek($fh,$pos,0);
      }
     }
    }
   }
  }
  close($fh);
  return ($w > 0 && $h > 0) ? {w=>$w,h=>$h,bits=>($bps == 16 ? 10 : 8),format=>"tiff"} : undef;
 }
 close($fh);
 # TGA: no magic bytes; rely on extension + valid header fields.
 if($path=~/\.tga\z/i && $n >= 18) {
  my ($id_len,$cmap,$itype,undef,undef,undef,undef,undef,$w,$h,$bpp)=unpack("CCCvvCvvvvCC",$hd);
  if(($itype == 1 || $itype == 2 || $itype == 3 || $itype == 9 || $itype == 10 || $itype == 11)
     && $w > 0 && $h > 0 && ($bpp == 8 || $bpp == 15 || $bpp == 16 || $bpp == 24 || $bpp == 32)) {
   return {w=>$w,h=>$h,bits=>8,format=>"tga"};
  }
 }
 return undef;
}

# Ted's PiTPG-sets/*-16bit/*.png store 10-bit codes left-aligned (code << 6,
# low 6 bits zero). pitpgd reads them as s16 >> 6, whereas ofApp's float
# texture quantizes round(s16 * 1023 / 65535), which is off by -1 for codes
# >= 512. Replicating the top 6 bits into the low 6 bits maps every 10-bit
# code 0..1023 back to itself through both s16 >> 6 and round(s16*1023/65535).
sub ted_16bit_replicate_buf {
 my ($buf)=@_;
 return "" if(!defined($buf) || $buf eq "");
 my $len=length($buf);
 my $out="";
 my $chunk=65536;
 for(my $off=0; $off < $len; $off+=$chunk) {
  $out.=pack("n*",map { ($_ & 0xFFC0) | ($_ >> 10) } unpack("n*",substr($buf,$off,$chunk)));
 }
 return $out;
}

1;
