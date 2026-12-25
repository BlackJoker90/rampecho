#
# PGenerator+ — Resolve Calibration XML Protocol (Client Mode)
#
# Connects outbound to calibration software (reference, HCFR, DisplayCAL)
# that is listening on a TCP port (default 20002).
#
# Wire format: 4-byte big-endian length prefix + UTF-8 XML payload
#
# XML format (standard Resolve):
#   <calibration>
#     <color red="512" green="512" blue="512" bits="10"/>
#     <background red="0" green="0" blue="0"/>
#     <geometry x="0" y="0" cx="1" cy="1"/>
#   </calibration>
#
# Connection is triggered via:
#   - Web UI "Connect" button → /api/resolve/connect
#   - Setting resolve_ip in PGenerator.conf + reboot
#

###############################################
#         Resolve Connection Thread           #
###############################################
sub resolve_connection_thread (@) {
 &log("Resolve: connection thread started");
 # Outer eval: an uncaught die in a detached ithread can take down the whole
 # process (WebUI "offline") on some Perl builds. Never let this thread exit.
 while(1) {
  eval {
  # Wait until a connection is requested
  {
   lock($resolve_request_ip);
   until($resolve_request_ip ne "") {
    cond_wait($resolve_request_ip);
   }
  }
  my $ip;
  my $port;
  {
   lock($resolve_request_ip);
   $ip=$resolve_request_ip;
   $port=$resolve_request_port||$port_resolve;
   $resolve_request_ip="";
   $resolve_request_port="";
  }
  &log("Resolve: connecting to $ip:$port");
  # NOTE: the "connected" client state is published INSIDE resolve_connect only
  # after the socket is truly ESTABLISHED -- not here -- so /api/resolve/status
  # (and the connect modal's poll) do not flip to connected while still dialing
  # an unreachable IP, which would slam the modal shut before the operator can
  # Cancel a mistyped address.
  # Set by resolve_connect once the socket is established (this thread's
  # copy, not shared).
  $resolve_session_up=0;
  eval { &resolve_connect($ip,$port); };
  &log("Resolve: session error: $@") if($@);
  # A connect that failed never had the output: another client's status
  # and patch stay. After a session the status line is cleared only while
  # it still names Resolve, and black only goes over an output no other
  # client has (the status line names the newest session).
  if($resolve_session_up) {
   &log("Resolve: disconnected from $ip:$port");
   $calibration_dialed="" if($calibration_dialed eq "Resolve|$ip");
   my $owner=$calibration_client_software;
   if($owner eq "Resolve") {
    $calibration_client_ip="";
    $calibration_client_software="";
   }
   eval {
    lock($resolve_last_pattern);
    $resolve_last_pattern="";
   };
   # Show black pattern when disconnected
   eval { &create_pattern_file("RECTANGLE","$w_s,$h_s",100,"$bg_default","","","","",1,"resolve"); } if($owner eq "Resolve" || $owner eq "");
  }
  };
  if($@) {
   &log("Resolve: connection thread recovered from: $@");
   select(undef,undef,undef,0.5);
  }
 }
}

###############################################
#      Resolve Trigger Connect (API call)     #
###############################################
sub resolve_trigger_connect (@) {
 my ($ip,$port)=@_;
 $port=$port_resolve if(!$port);
 &log("Resolve: trigger connect to $ip:$port");
 # Force-close any existing session first so the thread is free to accept
 # a new connect request (session loop is blocked on interruptible read).
 # Guard lock: if share() was mis-ordered at boot the lock croaks and the
 # whole connect path used to abort before queuing the new peer.
 eval {
  lock($resolve_disconnect_request);
  $resolve_disconnect_request=1 if($calibration_client_software eq "Resolve");
 };
 if($@) {
  &log("Resolve: disconnect flag lock failed (shared var?): $@");
 }
 for(my $i=0; $i<30; $i++) {
  last if($calibration_client_software ne "Resolve");
  select(undef,undef,undef,0.1);
 }
 {
  lock($resolve_request_ip);
  $resolve_request_ip=$ip;
  $resolve_request_port=$port;
  cond_signal($resolve_request_ip);
 }
 &log("Resolve: connect request queued for $ip:$port");
}

###############################################
#         Resolve Outbound Connect            #
###############################################
sub resolve_connect (@) {
 my $ip=shift;
 my $port=shift;
 my $socket;
 # Clear any stale disconnect flag from a previous session
 eval {
  lock($resolve_disconnect_request);
  $resolve_disconnect_request=0;
 };
 # Connect BLOCKING but BOUNDED. IO::Socket::INET's Timeout param is NOT usable
 # here: it makes new() do a NON-BLOCKING connect + internal select(), which is
 # unreliable in threaded Perl on this platform (the kernel completes the
 # handshake and the calibration PC shows "connected", but new() still returns a
 # dead/undef socket, so PGenerator reports a false "connection failed"). And
 # NEVER use alarm()/SIGALRM to bound it: process-global SIGALRM can interrupt
 # the wrong thread and take the whole daemon down (WebUI offline).
 # So: create the socket unconnected, arm SO_SNDTIMEO, then do a plain blocking
 # connect(). SO_SNDTIMEO bounds the connect to ~$connect_timeout s (verified on
 # this platform) so a mistyped/unreachable IP fails fast instead of the
 # kernel's ~127s SYN timeout -- that lets the operator Cancel and retry, and
 # frees this single connection thread for the corrected address.
 # CAUTION: a SO_SNDTIMEO-timed-out connect() returns TRUE with $!=EINPROGRESS
 # while the socket is NOT actually connected, so establishment MUST be
 # confirmed with ->connected (getpeername), never the connect() return value.
 my $connect_timeout=10;
 eval {
  $socket=IO::Socket::INET->new(Proto=>'tcp');
  if($socket) {
   $socket->setsockopt(SOL_SOCKET, Socket::SO_SNDTIMEO(), pack('l!l!',$connect_timeout,0));
   my $ia=Socket::inet_aton($ip);
   $socket->connect(Socket::pack_sockaddr_in($port,$ia)) if($ia);
  }
 };
 if(!$socket || !$socket->connected) {
  my $err=$@||$!||"refused/unreachable/timed out";
  &log("Resolve: connection failed to $ip:$port: $err");
  # Clear any Cancel/disconnect request so it does not carry into the next try.
  eval { lock($resolve_disconnect_request); $resolve_disconnect_request=0; };
  return;
 }
 &log("Resolve: connected to $ip:$port");
 # Publish "connected" now that the socket is truly ESTABLISHED (verified via
 # ->connected above). Until this point status reports disconnected/connecting,
 # so the WebUI keeps the connect modal (with Cancel) up while dialing.
 $resolve_session_up=1;
 $calibration_client_ip=$ip;
 $calibration_client_software="Resolve";
 $calibration_dialed="Resolve|$ip";
 # Arm SO_LINGER so any close path (requested or peer EOF) issues TCP RST.
 # DisplayCAL never reads the socket and only re-arms its wait() popup after
 # a failed sendall; graceful FIN can leave Windows sockets still "connected".
 eval {
  $socket->setsockopt(SOL_SOCKET, SO_LINGER, pack("ii",1,0))
   or die "setsockopt SO_LINGER: $!";
 };
 &log("Resolve: SO_LINGER=0 arm failed: $@") if($@);
 my $last_pattern_key="";
 my $was_disconnect=0;
 while(1) {
  #
  # Read 4-byte big-endian length prefix (interruptible for disconnect)
  #
  my $hdr;
  my $n=&resolve_read_exact_interruptible($socket,\$hdr,4);
  if($n == -1) {
   $was_disconnect=1;
   last;
  }
  last if($n != 4);
  my $len=unpack("N",$hdr);
  if($len <= 0 || $len > 65536) {
   &log("Resolve: bad message length: $len");
   last;
  }
  #
  # Read XML payload
  #
  my $xml;
  $n=&resolve_read_exact_interruptible($socket,\$xml,$len);
  if($n == -1) {
   $was_disconnect=1;
   last;
  }
  last if($n != $len);
  &resolve_handle_message($xml,\$last_pattern_key);
 }
 if($was_disconnect) {
  &log("Resolve: disconnect requested, closing socket");
 }
 &resolve_force_close_socket($socket);
 {
  lock($resolve_disconnect_request);
  $resolve_disconnect_request=0;
 }
}

###############################################
#        Resolve Handle One Message           #
###############################################
# One XML message: parse it and draw its patch. $last_pattern_key_ref holds
# the last drawn pattern (its key, then the text written for the renderer)
# so a re-sent one is not drawn again.
sub resolve_handle_message (@) {
 my ($xml,$last_pattern_key_ref)=@_;
 &log("Resolve RECV: $xml");
 #
 # Parse XML
 #
 my $hash;
 eval {
  $hash=XMLin($xml,ForceArray=>0,KeyAttr=>[]);
 };
 if($@) {
  &log("Resolve: XML parse error: $@");
  return;
 }
 #
 # Extract pattern data (Standard Resolve: <color/> <background/> <geometry/>)
 #
 my ($r_p,$g_p,$b_p,$r_bg,$g_bg,$b_bg,$bits,$bg_bits)=(0,0,0,0,0,0,8);
 my ($geom_x,$geom_y,$geom_cx,$geom_cy)=(0,0,1,1);
 if(ref($hash->{color}) eq 'HASH') {
  $r_p=int($hash->{color}{red}||0);
  $g_p=int($hash->{color}{green}||0);
  $b_p=int($hash->{color}{blue}||0);
  $bits=int($hash->{color}{bits}||8);
 }
 if(ref($hash->{background}) eq 'HASH') {
  $r_bg=int($hash->{background}{red}||0);
  $g_bg=int($hash->{background}{green}||0);
  $b_bg=int($hash->{background}{blue}||0);
 }
 if(ref($hash->{geometry}) eq 'HASH') {
  $geom_x=&resolve_float($hash->{geometry}{x});
  $geom_y=&resolve_float($hash->{geometry}{y});
  $geom_cx=&resolve_float($hash->{geometry}{cx}||"1");
  $geom_cy=&resolve_float($hash->{geometry}{cy}||"1");
 }
 #
 # LightSpace format fallback: <shapes><rectangle>...</rectangle></shapes>
 #
 if(!ref($hash->{color}) && ref($hash->{shapes}) eq 'HASH') {
  my $rects=$hash->{shapes}{rectangle};
  my @rect_list=ref($rects) eq 'ARRAY' ? @$rects : ($rects);
  if(@rect_list >= 1) {
   my $fg=(@rect_list >= 2) ? $rect_list[1] : $rect_list[0];
   my $col=$fg->{colex}||$fg->{color};
   if(ref($col) eq 'HASH') {
    $r_p=int($col->{red}||0);
    $g_p=int($col->{green}||0);
    $b_p=int($col->{blue}||0);
    $bits=int($col->{bits}||8);
   }
   if(ref($fg->{geometry}) eq 'HASH') {
    $geom_x=&resolve_float($fg->{geometry}{x});
    $geom_y=&resolve_float($fg->{geometry}{y});
    $geom_cx=&resolve_float($fg->{geometry}{cx}||"1");
    $geom_cy=&resolve_float($fg->{geometry}{cy}||"1");
   }
   if(@rect_list >= 2) {
    # Read as on the Network Server door: the finer code first (a background
    # may carry an 8-bit color only), and none that its depth does not have.
    my $rect=$rect_list[0];
    if(exists($rect->{colex}) || exists($rect->{color})) {
     ($bg_bits,$r_bg,$g_bg,$b_bg)=map { int($_) } &lightspace_color($rect);
     if(!$bg_bits) {
      &log("Resolve: patch not drawn: its background is no 8, 10 or 12-bit code");
      return;
     }
    }
   }
  }
 }
 #
 # bits is the precision of the codes in this message, not an output
 # setting: Resolve only sends patches (webui_signal_owner), the signal
 # stays what the WebUI set. resolve_draw_pattern maps the codes onto it.
 #
 if($bits != 8 && $bits != 10 && $bits != 12) {
  &log("Resolve: patch with bits=\"$bits\" not drawn: only 8, 10 or 12-bit codes are defined");
  return;
 }
 $bg_bits//=$bits;
 #
 # Create pattern from color/background/geometry. Dedupe on the RAW sent
 # values PLUS the operator override knobs, so a knob change redraws even
 # when the software re-sends the same pattern. The raw pattern is also
 # stored so the WebUI can redraw it immediately when a knob changes
 # (resolve_redraw_last) without waiting for the next message.
 #
 my $pattern_key="$r_p,$g_p,$b_p;$r_bg,$g_bg,$b_bg;$geom_x;$geom_y;$geom_cx;$geom_cy;$bits/$bg_bits;"
  .($pgenerator_conf{"resolve_force_center"}||"")."/".($pgenerator_conf{"resolve_patch_size"}||"").";${w_s}x$h_s;".&resolve_output_key();
 # Skipped only while it is still the pattern on the output: something else
 # drawn meanwhile, a refusal, or a renderer that does not run makes the same
 # message a new request.
 my ($last_key,$last_text)=split(/\n/,$$last_pattern_key_ref,2);
 return if($pattern_key eq ($last_key // "") && &pattern_file_holds($last_text) && &pattern_generator_is_running());
 $$last_pattern_key_ref="";
 {
  lock($resolve_last_pattern);
  $resolve_last_pattern="$r_p,$g_p,$b_p;$r_bg,$g_bg,$b_bg;$geom_x,$geom_y,$geom_cx,$geom_cy;$bits;$bg_bits";
 }
 # The protocol has no range: the codes are drawn as sent, in the range the
 # WebUI set (the client sets its levels to match the display). Resolve
 # neither takes the range nor gives one back, so a Calman or LightSpace
 # range stays theirs.
 $$last_pattern_key_ref="$pattern_key\n$pattern_last_written" if(&resolve_draw_pattern($r_p,$g_p,$b_p,$r_bg,$g_bg,$b_bg,$geom_x,$geom_y,$geom_cx,$geom_cy,$bits,$bg_bits));
}

###############################################
#   Force TCP RST close (DisplayCAL re-arm)   #
###############################################
# DisplayCAL's Resolve path never reads the socket and only re-shows its
# connection wait popup after the next sendall fails (no peer-disconnect
# watch). A graceful FIN can leave the peer socket half-open on Windows;
# SO_LINGER onoff=1 linger=0 + close produces RST so the next send fails.
sub resolve_force_close_socket (@) {
 my $socket=shift;
 return if(!$socket);
 # Do NOT shutdown() first: that can send a graceful FIN and leave the peer
 # in CLOSE_WAIT. DisplayCAL never reads the socket, so FIN-only often leaves
 # its next sendall succeeding. SO_LINGER+close alone produces RST.
 &log("Resolve: forcing TCP RST close (SO_LINGER=0)");
 eval {
  $socket->setsockopt(SOL_SOCKET, SO_LINGER, pack("ii",1,0))
   or die "setsockopt SO_LINGER: $!";
 };
 &log("Resolve: SO_LINGER set failed: $@") if($@);
 eval { $socket->close(); };
 &log("Resolve: close failed: $@") if($@);
}

###############################################
#          Resolve Read Exact Bytes           #
###############################################
sub resolve_read_exact (@) {
 my ($sock,$buf_ref,$wanted)=@_;
 $$buf_ref="";
 my $got=0;
 while($got < $wanted) {
  my $chunk;
  my $n=$sock->sysread($chunk,$wanted-$got);
  return $got if(!defined($n) || $n == 0);
  $$buf_ref.=$chunk;
  $got+=$n;
 }
 return $got;
}

###############################################
#   Resolve Read Exact (interruptible)        #
###############################################
# Like resolve_read_exact, but wakes every 0.5s to honor
# $resolve_disconnect_request so WebUI disconnect can RST the TCP session.
# Returns: $wanted on success, 0..$wanted-1 on EOF/error, -1 if disconnect
# was requested.
sub resolve_read_exact_interruptible (@) {
 my ($sock,$buf_ref,$wanted)=@_;
 $$buf_ref="";
 my $got=0;
 while($got < $wanted) {
  {
   lock($resolve_disconnect_request);
   if($resolve_disconnect_request) {
    return -1;
   }
  }
  my $rvec='';
  my $fn=fileno($sock);
  return $got if(!defined($fn) || $fn < 0);
  vec($rvec, $fn, 1)=1;
  my $nready=select(my $rout=$rvec, undef, undef, 0.5);
  if(!defined($nready) || $nready < 0) {
   return $got;
  }
  if($nready == 0) {
   next; # timeout — re-check disconnect flag
  }
  my $chunk;
  my $n=$sock->sysread($chunk,$wanted-$got);
  return $got if(!defined($n) || $n == 0);
  $$buf_ref.=$chunk;
  $got+=$n;
 }
 return $got;
}

###############################################
#          Resolve Float Helper               #
###############################################
sub resolve_float (@) {
 my $val=shift||"0";
 $val=~s/,/\./g;
 return $val+0;
}


# A code at a finer precision. Studio codes keep their place (white 235 is
# 940, BT.2100 Table 9), full-range codes their share of the scale (255 is
# 1023), as the renderer does it on RGB Full. On a YCbCr link the renderer then
# compresses the full-range result: a second rounding, which it spares codes
# that reach it in their own depth (126: 496 here, 497 there).
sub resolve_code_at_bits (@) {
 my ($code,$from,$to)=@_;
 return $code if($from == $to);
 my $top=(1 << $to)-1;
 my $dv=(&legacy_external_dv_source_max() == 4095);
 # As legacy_external_scale_dv_value: the highest code stays the highest.
 return $top if($dv && $code >= (1 << $from)-1);
 my $range=&resolve_source_range();
 my $studio=($dv || $range eq "LIMITED" || ($range eq "" && ($pgenerator_conf{"color_format"} || "0") ne "0"));
 my $v=&round_val($code*($studio ? 2**($to-$from) : $top/((1 << $from)-1)));
 return $v > $top ? $top : $v;
}

# The range the codes are drawn in. They go out as sent: on a Limited link
# they are video levels already (as for Calman and HCFR); untagged, the
# renderer took them for full range and compressed them a second time
# (16 -> 30 on RGB Limited).
sub resolve_source_range (@) {
 return &pattern_default_source_range((&effective_rgb_quant_range() == 1) ? "LIMITED" : "");
}

# What the drawn text depends on besides the message: the depth, range and
# format of the output, which can change without a new pattern.
sub resolve_output_key (@) {
 &sync_pattern_bits_default();
 return join("/",$bits_default,&resolve_source_range(),$pgenerator_conf{"color_format"} || 0,&legacy_external_dv_source_max());
}

###############################################
#      Resolve Draw Pattern (with overrides)  #
###############################################
# Applies the operator override knobs to a RAW received pattern and draws it.
# Returns 1 when the renderer was given the pattern, 0 when nothing was drawn.
sub resolve_draw_pattern (@) {
 my ($r_p,$g_p,$b_p,$r_bg,$g_bg,$b_bg,$geom_x,$geom_y,$geom_cx,$geom_cy,$bits,$bg_bits)=@_;
 $bits=8 if(!defined $bits || $bits !~/^(?:8|10|12)$/);
 # One depth for both: the finer one, so neither loses a step.
 if($bg_bits && $bg_bits != $bits) {
  # A code its own depth does not have is refused, not taken for the highest.
  if((grep { $_ > (1 << $bits)-1 } ($r_p,$g_p,$b_p)) || (grep { $_ > (1 << $bg_bits)-1 } ($r_bg,$g_bg,$b_bg))) {
   &log("Resolve: patch $r_p,$g_p,$b_p ($bits bit) on $r_bg,$g_bg,$b_bg ($bg_bits bit) not drawn: a code is above its depth");
   return 0;
  }
  my $fine=$bg_bits > $bits ? $bg_bits : $bits;
  ($r_p,$g_p,$b_p)=map { &resolve_code_at_bits($_,$bits,$fine) } ($r_p,$g_p,$b_p);
  ($r_bg,$g_bg,$b_bg)=map { &resolve_code_at_bits($_,$bg_bits,$fine) } ($r_bg,$g_bg,$b_bg);
  $bits=$fine;
 }
 #
 # Patch-size override (WebUI Resolve card "Patch Size Override"): N% of
 # screen AREA, same convention as the meter Patch Size dropdown (linear
 # scale = sqrt(pct/100)). Keeps the sent window's centre and resizes
 # around it (clamped to the screen), so it composes with the software's
 # positioning and with "Force centered patch". Empty/invalid conf =
 # follow the software.
 #
 my $size_ovr=defined($pgenerator_conf{"resolve_patch_size"}) ? $pgenerator_conf{"resolve_patch_size"} : "";
 $size_ovr="" if($size_ovr!~/^\d+$/ || $size_ovr+0 < 1 || $size_ovr+0 > 100);
 if($size_ovr ne "") {
  if($size_ovr+0 >= 100) {
   ($geom_x,$geom_y,$geom_cx,$geom_cy)=(0,0,1,1);
  } else {
   my $s=sqrt(($size_ovr+0)/100.0);
   my $ctr_x=$geom_x+$geom_cx/2.0;
   my $ctr_y=$geom_y+$geom_cy/2.0;
   ($geom_cx,$geom_cy)=($s,$s);
   $geom_x=$ctr_x-$s/2.0;
   $geom_y=$ctr_y-$s/2.0;
   $geom_x=0 if($geom_x < 0); $geom_y=0 if($geom_y < 0);
   $geom_x=1.0-$s if($geom_x > 1.0-$s);
   $geom_y=1.0-$s if($geom_y > 1.0-$s);
  }
 }
 my $rgb_str="$r_p,$g_p,$b_p";
 my $bg_str="$r_bg,$g_bg,$b_bg";
 # Refused settings (command.pm signal_gate_conf): no patch on an output
 # the calibration program did not choose. The protocol has no reply.
 if((my $why=&signal_patches_refused()) ne "") {
  &log("Resolve: patch $rgb_str not drawn, settings are refused: $why");
  return 0;
 }
 # The codes are $bits-bit; the output depth is the WebUI's (this thread's
 # $bits_default follows the shared conf). Codes as fine as the output or
 # coarser are drawn with their own depth (8-bit codes on a 10-bit output
 # take the renderer's 8 -> 10-bit step, as G1 and HCFR patches do). Finer
 # codes are drawn at the output depth and scaled by the renderer
 # (SOURCE_MAX): BITS above the output would switch the output depth.
 # Standard Dolby Vision takes 12-bit codes, as for port 85 clients.
 &sync_pattern_bits_default();
 my ($draw,$source_max)=("RECTANGLE${bits}bit",0);
 if(&legacy_external_dv_source_max() == 4095) {
  ($draw,$rgb_str,$bg_str,$source_max)=&legacy_external_prepare_dv_pattern($draw,$rgb_str,$bg_str,$bits);
 } elsif($bits > $bits_default) {
  ($draw,$source_max)=("RECTANGLE",(1 << $bits) - 1);
 }
 my $source_range=&resolve_source_range();
 &clean_pattern_files();
 my $drawn;
 # Full field pattern (geometry covers entire screen)
 if($geom_cx >= 0.99 && $geom_cy >= 0.99) {
  $drawn=&create_pattern_file($draw,"$w_s,$h_s",100,"$rgb_str","$bg_str","","","",1,"resolve",$source_range,$source_max);
 } else {
  # Windowed pattern -- compute pixel dimensions from geometry fractions
  my $win_w=int($geom_cx*$w_s+0.5);
  my $win_h=int($geom_cy*$h_s+0.5);
  my $pos_x=int($geom_x*$w_s+0.5);
  my $pos_y=int($geom_y*$h_s+0.5);
  my $pos_str="$pos_x,$pos_y";
  # Center the window if caller specified origin 0,0 for a non-fullscreen window
  $pos_str=$position_default if($pos_x == 0 && $pos_y == 0);
  # Operator override (WebUI Resolve card "Force centered patch"): ignore
  # the sent window position -- DisplayCAL mirrors its measurement frame
  # position here, which is easy to leave off-center without noticing.
  # The protocol carries no client identity, so this applies to every
  # Resolve-protocol sender. Size still follows the sent geometry.
  $pos_str=$position_default if(($pgenerator_conf{"resolve_force_center"}||"") eq "1");
  $drawn=&create_pattern_file($draw,"$win_w,$win_h",100,"$rgb_str","$bg_str","$pos_str","","",1,"resolve",$source_range,$source_max);
 }
 return $drawn ? 1 : 0;
}

###############################################
#      Resolve Redraw Last Pattern            #
###############################################
# Redraw the last received Resolve pattern with the CURRENT override knobs.
# Called from the WebUI config-apply path so toggling the Resolve card
# settings updates the on-screen patch immediately instead of waiting for
# the calibration software's next pattern message.
sub resolve_redraw_last (@) {
 my $last;
 {
  lock($resolve_last_pattern);
  $last=$resolve_last_pattern;
 }
 return 0 if(!defined($last) || $last eq "");
 my ($rgb,$bg,$geom,$bits,$bg_bits)=split(";",$last);
 my ($r_p,$g_p,$b_p)=split(",",$rgb||"");
 my ($r_bg,$g_bg,$b_bg)=split(",",$bg||"");
 my ($gx,$gy,$gcx,$gcy)=split(",",$geom||"");
 return 0 if(!defined($b_p) || !defined($gcy));
 &log("Resolve: redrawing last pattern with updated override settings");
 &resolve_draw_pattern($r_p,$g_p,$b_p,$r_bg,$g_bg,$b_bg,$gx,$gy,$gcx,$gcy,$bits,$bg_bits);
 return 1;
}

return 1;
