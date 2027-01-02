try {
  window.storyboard = await fetch('/manifest.json').then(r => {
    if (!r.ok) throw Error('Storyboard unavailable');
    return r.json();
  });
  if(['cinematic','wheel_camera'].includes(window.storyboard.template_id)) await import('./cinematic.js');
  else if(window.storyboard.template_id==='hydraulic_jack') await import('./jack.js');
  else if(window.storyboard.template_id==='bridge_fingers') await import('./bridge.js');
  else if(window.storyboard.template_id==='zipper') await import('./zipper.js');
  else if(window.storyboard.template_id==='panama') await import('./panama.js');
  else if(window.storyboard.template_id==='baltimore') await import('./baltimore.js');
  else if(window.storyboard.template_id==='differential') await import('./differential.js');
  else if(window.storyboard.template_id==='magnetic_strip') await import('./magnetic_strip.js');
  else if(window.storyboard.template_id==='tape_shop') await import('./tape_scene.js');
  else await import(window.storyboard.kind === 'story' ? './story_scene.js' : './scene.js');
} catch (error) {
  const panel = document.querySelector('#error');
  panel.style.display = 'block';
  panel.textContent = error.message;
  throw error;
}
