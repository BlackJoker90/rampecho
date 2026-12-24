package PGSelfTestClients;
#
# PGSelfTestClients - the self-test's walks through the calibration clients'
# own connections.
#
# pgen_selftest.pl's signal modes write the pattern file themselves, so they
# prove the renderer and the link, not what happens to a patch on its way in:
# the client's command, the conversion to the output's depth, the background
# it keeps, its window. A walk here talks to the daemon as the client does
# (Calman on port 2100, a classic client and ColourSpace's PiTPG on port 85,
# DaVinci Resolve over the connection the Pi opens) and compares what is
# scanned out with the codes that were sent.
#
# This file only holds the protocols, the walks and what to expect of them.
# Everything that touches a socket, the settings or the output comes in as
# $io (run_walk), so the tests run the same walks against the daemon's
# handlers without a Pi.
#
# Not walked: Calman's INIT and CONF_FORMAT (they switch the resolution and
# store Calman's own mode), port 2101, HCFR, LightSpace, HDR, Dolby Vision or
# Y'CbCr over a client's connection, and on port 85 RGB Limited ("RGB=" names
# no range).
#
use strict;
use warnings;
use JSON::PP ();
use PGSelfTestCheck ();

my $JSON=JSON::PP->new->utf8->canonical;

# How each client talks. frame($message) is what goes on the socket.
# take(\$buffer) cuts one whole reply off the buffer: undef while there is
# none, "" when the command was accepted, else what was answered. bye is the
# message a client leaves with. software is the name the daemon lists the
# session under, where the session list has none (Resolve).
our %DOOR=(
 calman=>{ port=>2100, bye=>"SHUTDOWN",
  frame=>sub { return "\x02$_[0]\x03"; },
  take=>sub {
   my $buf=shift;
   return undef if($$buf eq "");
   my $byte=substr($$buf,0,1,"");
   return $byte eq "\x06" ? "" : $byte eq "\x15" ? "NAK" : sprintf("0x%02x",ord($byte));
  } },
 # Leaves with a restart, which the daemon skips when the renderer already
 # sends the settings in the conf: a client that goes between writing a
 # setting and its restart would leave the output on the old one.
 port85=>{ port=>85, bye=>"RESTARTPGENERATOR:",
  frame=>sub { return "$_[0]\x02\r"; },
  take=>sub {
   my $buf=shift;
   return undef if($$buf!~s/^(.*?)\x02\r//s);
   my $reply=$1;
   return "" if($reply!~/^ERR/);
   $reply=~s/[^\x20-\x7e]+/ /g;
   return substr($reply,0,160);
  } },
 # Only the error's code is passed on: a reply can carry more of the device
 # than a report that gets posted should.
 pitpg=>{ port=>85, magic=>"PTG2", bye=>'{"id":99,"op":"bye"}',
  frame=>sub { return pack("N",length($_[0])).$_[0]; },
  take=>sub {
   my $buf=shift;
   return undef if(length($$buf) < 4 || length($$buf) < 4+unpack("N",$$buf));
   my $n=unpack("N",substr($$buf,0,4,""));
   my $reply=eval { $JSON->decode(substr($$buf,0,$n,"")) };
   return "not understood" if(ref($reply) ne "HASH");
   return "" if($reply->{ok});
   my $code=ref($reply->{error}) eq "HASH" ? ($reply->{error}{code} // "") : "";
   return $code=~/^\w{1,40}\z/ ? "error $code" : "error";
  } },
 # The Pi dials out; the protocol has no reply.
 resolve=>{ dials_in=>1, software=>"Resolve",
  frame=>sub { return pack("N",length($_[0])).$_[0]; } },
);

# Resolve's message: the patch and its background in one depth, the window as
# fractions of the picture.
sub _resolve_xml {
 my ($bits,$rgb,$bg)=@_;
 return sprintf('<?xml version="1.0" encoding="utf-8"?><calibration><color red="%d" green="%d" blue="%d" bits="%d"/><background red="%d" green="%d" blue="%d" bits="%d"/><geometry x="0.25" y="0.25" cx="0.5" cy="0.5"/></calibration>',
                @$rgb,$bits,@$bg,$bits);
}
# ColourSpace's over the same connection: each rectangle names its code twice,
# in 8 bit (color) and finer (colex).
sub _colourspace_xml {
 my ($rgb,$bg)=@_;
 my $code=sub { return sprintf('<color red="%d" green="%d" blue="%d"/><colex red="%d" green="%d" blue="%d" bits="10"/>',(map { $_ >> 2 } @{$_[0]}),@{$_[0]}); };
 return '<calibration><shapes><rectangle>'.$code->($bg).'<geometry x="0" y="0" cx="1" cy="1"/></rectangle><rectangle>'.$code->($rgb).
        '<geometry x="0.25" y="0.25" cx="0.5" cy="0.5"/></rectangle></shapes></calibration>';
}
sub _pitpg_patch {
 my ($bits,$rgb,$bg)=@_;
 return sub { return $JSON->encode({id=>2,op=>"patch",range=>"legal",bits=>$bits,rgb=>$rgb,background=>$bg,rect=>[&half_window(@_)]}); };
}

# The walks. way is how the client reaches the Pi, config the output a walk
# starts on, range and depth describe it. A step is one of
#  say    the client sends a message (text, or a sub of the output's width and
#         height); "refuse" when the daemon has to turn it down
#  apply  the settings change in the WebUI meanwhile
#  clear  something else than the client draws meanwhile
#  mode   the output takes another resolution
#  leave  the client disconnects
# rgb, bg and bits are the codes on screen after it, as sent; without them the
# patch from before must still be there ("keeps") or is not looked at. half:
# the patch is the middle half of the picture, to the pixel. sets: what the
# step changes on the link. deep: needs a 10-bit link.
# No step has the codes of the one before it, in this walk or the one before:
# a client whose patch is not drawn must not pass on the picture still there.
our @WALKS=(
 { id=>"client_calman", label=>"Calman", door=>"calman", way=>"Port 2100",
   config=>{signal_mode=>"sdr",color_format=>"0",max_bpc=>"8",rgb_quant_range=>"1"}, range=>"LIMITED", depth=>8,
   steps=>[
    { name=>"RGB_B", say=>"RGB_B:0720,0252,0504,0204", bits=>10, rgb=>[720,252,504], bg=>[204,204,204] },
    { name=>"RGB_S", say=>"RGB_S:0240,0840,0440,025", bits=>10, rgb=>[240,840,440], bg=>[204,204,204], half=>1 },
    { name=>"Bits 10", say=>"CONF_LEVEL:Bits 10", sets=>{depth=>10}, deep=>1 },
    # The background of the 8-bit RGB_B stays Calman's 10-bit code.
    { name=>"RGB_S in 10 bit", say=>"RGB_S:0722,0253,0505,025", bits=>10, rgb=>[722,253,505], bg=>[204,204,204], half=>1, deep=>1 },
    { name=>"RGB_A in 10 bit", say=>"RGB_A:0503,0721,0254,0101,0102,0103,025", bits=>10, rgb=>[503,721,254], bg=>[101,102,103], half=>1, deep=>1 },
    { name=>"Range Full", say=>"CONF_LEVEL:Range Full", sets=>{range=>"FULL"}, override=>"calman_range" },
    { name=>"RGB_S in Full", say=>"RGB_S:0068,0936,0512,025", bits=>10, rgb=>[68,936,512], bg=>[204,204,204] },
    { name=>"SHUTDOWN", leave=>1, sets=>{range=>"LIMITED"} },
   ] },
 { id=>"client_port85", label=>"Port 85", door=>"port85", way=>"Port 85, classic commands",
   config=>{signal_mode=>"sdr",color_format=>"0",max_bpc=>"8",rgb_quant_range=>"2"}, range=>"FULL", depth=>8,
   steps=>[
    { name=>"RGB in 8 bit", say=>sub { return &_port85_rgb("RECTANGLE8bit","200,90,40","60,61,62",@_); }, bits=>8, rgb=>[200,90,40], bg=>[60,61,62], half=>1 },
    { name=>"Max BPC 10", say=>"CMD:SET_PGENERATOR_CONF_MAX_BPC:10", deep=>1 },
    { name=>"Restart", say=>"RESTARTPGENERATOR:", sets=>{depth=>10}, deep=>1 },
    { name=>"RGB in 10 bit", say=>sub { return &_port85_rgb("RECTANGLE10bit","302,605,903","205,206,207",@_); }, bits=>10, rgb=>[302,605,903], bg=>[205,206,207], half=>1, deep=>1 },
    { name=>"RGB in 8 bit on 10", say=>sub { return &_port85_rgb("RECTANGLE8bit","90,40,200","62,60,61",@_); }, bits=>8, rgb=>[90,40,200], bg=>[62,60,61], half=>1, deep=>1 },
    # A client that names no depth means 8 bit (PGenerator 1.6).
    { name=>"RGB without a depth", say=>sub { return &_port85_rgb("RECTANGLE","180,63,126","59,64,58",@_); }, bits=>8, rgb=>[180,63,126], bg=>[59,64,58], half=>1, deep=>1 },
    { name=>"Disconnect", leave=>1 },
   ] },
 { id=>"client_pitpg", label=>"PiTPG", door=>"pitpg", way=>"Port 85, ColourSpace's PiTPG protocol",
   config=>{signal_mode=>"sdr",color_format=>"0",max_bpc=>"8",rgb_quant_range=>"1"}, range=>"LIMITED", depth=>8,
   steps=>[
    { name=>"Hello", say=>'{"id":1,"op":"hello","protocol":2,"client":"rampecho self-test"}' },
    { name=>"Patch in 8 bit", say=>&_pitpg_patch(8,[70,150,210],[45,46,47]), bits=>8, rgb=>[70,150,210], bg=>[45,46,47], half=>1 },
    { name=>"Patch in 10 bit", say=>&_pitpg_patch(10,[641,333,777],[181,182,183]), bits=>10, rgb=>[641,333,777], bg=>[181,182,183], half=>1, sets=>{depth=>10}, deep=>1 },
    # An image that is not there, with another range: nothing may change.
    { name=>"Missing image", say=>'{"id":3,"op":"image_show","range":"full","frames":[{"file":"rampecho-selftest-not-there.png","ms":1000}]}', refuse=>1, keeps=>1 },
    { name=>"Bye", leave=>1, sets=>{depth=>8,range=>"LIMITED"} },
   ] },
 # Last: it changes the resolution.
 { id=>"client_resolve", label=>"Resolve", door=>"resolve", way=>"The Pi connects to the client",
   config=>{signal_mode=>"sdr",color_format=>"0",max_bpc=>"8",rgb_quant_range=>"1"}, range=>"LIMITED", depth=>8,
   # The WebUI's Resolve card can move and resize every patch.
   not_with=>{resolve_force_center=>qr/^1\z/,resolve_patch_size=>qr/^\d+\z/}, not_with_text=>"The Resolve card's patch override is on. Switch it off to test this connection.",
   steps=>[
    { name=>"Patch in 8 bit", say=>&_resolve_xml(8,[180,63,126],[51,52,53]), bits=>8, rgb=>[180,63,126], bg=>[51,52,53], half=>1 },
    { name=>"WebUI black", clear=>1 },
    { name=>"The same patch again", say=>&_resolve_xml(8,[180,63,126],[51,52,53]), bits=>8, rgb=>[180,63,126], bg=>[51,52,53] },
    { name=>"WebUI to 10 bit", apply=>{max_bpc=>"10"}, sets=>{depth=>10}, deep=>1 },
    { name=>"Patch in 8 bit on 10", say=>&_resolve_xml(8,[126,180,63],[53,52,51]), bits=>8, rgb=>[126,180,63], bg=>[53,52,51], deep=>1 },
    { name=>"ColourSpace patch in 10 bit", say=>&_colourspace_xml([811,455,299],[205,206,207]), bits=>10, rgb=>[811,455,299], bg=>[205,206,207], half=>1, deep=>1 },
    { name=>"Other resolution", mode=>1 },
    { name=>"Patch in the other resolution", say=>&_resolve_xml(8,[63,126,180],[52,53,51]), bits=>8, rgb=>[63,126,180], bg=>[52,53,51], half=>1, after_mode=>1 },
    { name=>"Disconnect", leave=>1 },
   ] },
);

sub half_window { my ($w,$h)=@_; return map { int($_+0.5) } ($w/4,$h/4,$w/2,$h/2); }

# RGB=DRAW;DIMENSIONS;RESOLUTION;RGB;BACKGROUND;POSITION;TEXT
sub _port85_rgb {
 my ($draw,$rgb,$bg,$w,$h)=@_;
 my ($x,$y,$pw,$ph)=&half_window($w,$h);
 return "RGB=$draw;$pw,$ph;100;$rgb;$bg;$x,$y;";
}

sub codes_on_link { my ($codes,$bits,$depth,$range)=@_; return join(" ",map { PGSelfTestCheck::rgb_code_at($_,$bits,$depth,$range) } @$codes); }

# Whether the patch ends exactly at the window's edges: the pixels just inside
# two opposite corners, and one just outside of each edge.
sub edge_probes {
 my ($x,$y,$w,$h)=@_;
 return (["top left corner",$x,$y,1],["bottom right corner",$x+$w-1,$y+$h-1,1],
         ["left edge",$x-1,$y,0],["top edge",$x,$y-1,0],["right edge",$x+$w,$y+$h-1,0],["bottom edge",$x+$w-1,$y+$h,0]);
}

sub range_word { my $r=shift; return $r eq "FULL" ? "Full" : $r eq "LIMITED" ? "Limited" : $r; }

# Runs one walk. $io:
#  size()              -> (width,height,why) of the output: why it could not
#                         be read, "" with 0 when nothing is scanned out
#  open($door)         -> "" or why the client could not connect
#  talk($bytes,$take)  -> what $take makes of the reply ("" accepted); "no
#                         answer", "connection lost" or "not connected" when
#                         there was none, which is no refusal; without $take
#                         it only sends
#  shut($bye)          -> the client is gone from the daemon: "" or why not
#  apply($config)      -> (error,refusal), as pgen_selftest.pl apply_config
#  clear()             draws something else through the WebUI
#  other_mode()        -> (config,label), or (undef,why not)
#  link()              -> {depth,range,csc,why,tag}: read on the output; why
#                         names what could not be read, tag where the range
#                         came from when not from the packet that is sent
#  scan($x,$y,$w,$h)   -> (codes,why): "r g b" of a uniform area, a range per
#                         channel else, words when the scanout holds no codes,
#                         "" with why when it cannot be read
#  conf($key)          -> the setting's value
#  check($label,$expect,$got,$ok,$info,$swatch)
#  step($name)         -> "" to go on, else why the walk has to end here
#  pause($seconds)
# $deep: whether the output carries 10-bit RGB. Returns
# {stopped,unread,left_out=>[...]}: why it ended early, what could not be
# read, the steps that did not run.
sub run_walk {
 my ($walk,$io,$deep)=@_;
 my $door=$DOOR{$walk->{door}};
 my %out=(stopped=>"",unread=>"",left_out=>[]);
 my ($depth,$range)=($walk->{depth},$walk->{range});
 my ($w,$h,$shown,$moved);

 # The size of the output: 1, or 0 with a check that says why there is none.
 my $measure=sub {
  my $name=shift;
  ($w,$h,my $why)=$io->{size}->();
  return 1 if($w && $h);
  $why//="";
  $io->{check}->($name,"a picture",$why ne "" ? "not verified ($why)" : "nothing is being scanned out",0,$why ne "" ? 1 : 0);
  $out{unread}=$why if($why ne "");
  return 0;
 };
 # A probe is asked again for up to 3 s: the first frame after a change can
 # still be the one from before. What an earlier try read decides when a later
 # one cannot be read: that must not hide a wrong code.
 my $read=sub {
  my ($done,@area)=@_;
  my ($got,$why)=("","");
  for(my $try=0;$try<7;$try++) {
   $io->{pause}->(0.5) if($try);
   my ($codes,$unread)=$io->{scan}->(@area);
   if($codes eq "") { $why=$unread; next; }
   $got=$codes;
   last if($done->($got));
  }
  return ($got,$why);
 };
 my $codes=sub {
  my ($label,$want,$swatch,@area)=@_;
  my ($got,$why)=$read->(sub { $_[0] eq $want },@area);
  if($got eq "") {
   $io->{check}->($label,$want,"not verified ($why)",0,1);
   $out{unread}=$why;
   return "";
  }
  $io->{check}->($label,$want,$got,$got eq $want,0,$swatch);
  return $got=~/^\d/ ? $got : "";
 };
 my $provable=1;
 # Up to 15 s: a command can be answered, and a client gone, while the
 # renderer it restarts is still coming up.
 my $link=sub {
  my ($label)=@_;
  my $want="$depth-bit ".&range_word($range);
  my ($l,$got)=({},"");
  for(my $try=0;$try<31;$try++) {
   $io->{pause}->(0.5) if($try);
   $l=$io->{link}->();
   last if(($l->{why} // "") ne "");
   $got="$l->{depth}-bit ".&range_word($l->{range});
   last if($got eq $want);
  }
  $label.=$l->{tag} // "";
  $provable=$l->{csc} ? 1 : 0;
  $out{unread}="the range CSC is active after the framebuffer" if(!$provable);
  if(($l->{why} // "") ne "") {
   $io->{check}->($label,$want,"not verified ($l->{why})",0,1);
   $out{unread}=$l->{why};
   return;
  }
  $io->{check}->($label,$want,$got,$got eq $want);
 };
 my $picture=sub {
  my ($name,$step)=@_;
  my ($want,$behind)=map { &codes_on_link($_,$step->{bits},$depth,$range) } ($step->{rgb},$step->{bg});
  my ($r,$g,$b)=@{$step->{rgb}};
  my $patch=$codes->("$name: patch",$want,{r=>$r,g=>$g,b=>$b,max=>(1 << $step->{bits})-1,full=>($range eq "FULL" ? 1 : 0),bits=>$step->{bits}},int($w/2)-32,int($h/2)-32,64,64);
  my $around=$codes->("$name: background",$behind,undef,0,0,16,16);
  # Only where the middle half has whole pixels for edges. Compared with what
  # the patch and the background read, so a wrong code is not a wrong window.
  return if(!$step->{half} || $w % 4 || $h % 4 || $patch eq "" || $around eq "");
  my @off;
  foreach my $p (&edge_probes(&half_window($w,$h))) {
   my ($edge,$x,$y,$inside)=@$p;
   my ($got,$why)=$io->{scan}->($x,$y,1,1);
   if($got eq "") { $io->{check}->("$name: window",&window_text($w,$h),"not verified ($why)",0,1); $out{unread}=$why; return; }
   push(@off,$edge) if($got ne ($inside ? $patch : $around));
  }
  @off=("no edge between patch and background") if($patch eq $around);
  $io->{check}->("$name: window",&window_text($w,$h),@off ? "off: ".join(", ",@off) : "exact",!@off);
 };

 my $failed=$io->{open}->($walk->{door});
 if($failed ne "") {
  $io->{check}->("Connection","accepted",$failed,0);
  $io->{shut}->("");
  return \%out;
 }
 if(!$measure->("Output")) {
  $io->{shut}->($door->{bye});
  return \%out;
 }
 $link->("Start");
 foreach my $step (@{$walk->{steps}}) {
  my $name=$step->{name};
  if(($step->{deep} && !$deep) || ($step->{after_mode} && !$moved)) {
   push(@{$out{left_out}},$name) if($step->{deep});
   next;
  }
  if(!$step->{leave} && ($out{stopped}=$io->{step}->($name)) ne "") {
   $io->{shut}->($door->{bye});
   return \%out;
  }
  my $sets=$step->{sets} ? {%{$step->{sets}}} : undef;
  if($sets && $step->{override}) {
   # The user's own choice wins over what the client names.
   my $own=$io->{conf}->($step->{override}) // "";
   $sets->{range}=$own eq "2" ? "FULL" : "LIMITED" if($own=~/^[12]\z/);
  }
  if($step->{leave}) {
   my $why=$io->{shut}->($door->{bye});
   $io->{check}->($name,"session ended",$why,0) if($why ne "");
  } elsif($step->{clear}) {
   my $before=$shown ? &codes_on_link($shown->{rgb},$shown->{bits},$depth,$range) : "";
   my $gone=sub { $_[0]=~/^\d/ && $_[0] ne $before };
   $io->{clear}->();
   my ($got,$why)=$read->($gone,int($w/2)-32,int($h/2)-32,64,64);
   if($got eq "") {
    $io->{check}->($name,"another picture","not verified ($why)",0,1);
    $out{unread}=$why;
   }
   elsif(!$gone->($got)) { $io->{check}->($name,"another picture",$got,0); }
   $shown=undef;
  } elsif($step->{apply} || $step->{mode}) {
   my ($config,$label)=$step->{mode} ? $io->{other_mode}->() : ({%{$walk->{config}},%{$step->{apply}}},"");
   if(!$config) {
    $out{no_mode}=$label;
    next;
   }
   my ($error,$refusal)=$io->{apply}->($config);
   if($refusal && $step->{mode}) {
    $out{no_mode}=$refusal;
    next;
   }
   if($error || $refusal) {
    $io->{check}->($name,"applied",$error || $refusal,0);
    $io->{shut}->($door->{bye});
    return \%out;
   }
   if($step->{mode}) {
    if(!$measure->($name)) {
     $io->{shut}->($door->{bye});
     return \%out;
    }
    $moved=1;
   }
  } else {
   my $text=ref($step->{say}) ? $step->{say}->($w,$h) : $step->{say};
   my $answer=$io->{talk}->($door->{frame}->($text),$door->{take}) // "";
   if($step->{refuse}) {
    my $ok=($answer ne "" && $answer!~/^(?:no answer|connection lost|not connected)\z/) ? 1 : 0;
    $io->{check}->($name,"refused",$answer eq "" ? "accepted" : $answer,$ok);
    # What a refused command changed after its answer would show by then.
    $io->{pause}->(0.5);
   } elsif($answer ne "") {
    # What follows would only repeat this failure.
    $io->{check}->($name,"accepted",$answer,0);
    $io->{shut}->($door->{bye});
    return \%out;
   }
  }
  if($sets) {
   $depth=$sets->{depth} if($sets->{depth});
   $range=$sets->{range} if($sets->{range});
  }
  $link->("$name: link") if($sets || $step->{keeps});
  $shown=$step if($step->{rgb});
  my $picked=$step->{rgb} ? $step : $step->{keeps} ? $shown : undef;
  next if(!$picked);
  if($provable) { $picture->($name,$picked); }
  else { $io->{check}->("$name: patch",&codes_on_link($picked->{rgb},$picked->{bits},$depth,$range),"not verified (range CSC active)",0,1); }
 }
 return \%out;
}

sub window_text { my ($x,$y,$w,$h)=&half_window(@_); return "${w}x$h at $x,$y"; }

1;
