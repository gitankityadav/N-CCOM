import {useEffect,useMemo,useState} from 'react'
import {MapContainer,TileLayer,CircleMarker,Polyline,Popup,useMap} from 'react-leaflet'
import 'leaflet/dist/leaflet.css'

const validPoint=point=>Array.isArray(point)&&point.length===2&&point.every(Number.isFinite)&&point[0]>=-90&&point[0]<=90&&point[1]>=-180&&point[1]<=180&&(point[0]!==0||point[1]!==0)

function FitJourney({origin,destination,geometry,facilities}){
  const map=useMap()
  useEffect(()=>{
    const points=[]
    if(geometry?.length)points.push(...geometry.map(([lon,lat])=>[lat,lon]).filter(validPoint))
    else {if(validPoint(origin))points.push(origin);if(validPoint(destination))points.push(destination);if(!validPoint(destination))points.push(...facilities.map(item=>item.point))}
    if(!points.length)points.push(...facilities.map(item=>item.point))
    if(!points.length)return
    const fit=()=>{
      map.invalidateSize()
      if(points.length===1)map.setView(points[0],11,{animate:true})
      else map.fitBounds(points,{padding:[36,36],maxZoom:14,animate:true})
    }
    const first=requestAnimationFrame(()=>requestAnimationFrame(fit))
    const observer=typeof ResizeObserver!=='undefined'?new ResizeObserver(fit):null
    observer?.observe(map.getContainer())
    return()=>{cancelAnimationFrame(first);observer?.disconnect()}
  },[map,origin?.[0],origin?.[1],destination?.[0],destination?.[1],geometry,facilities])
  return null
}

export default function WeatherJourneyMap({visit={},fallbackHospitals=[],onRetry}){
  const [tileAttempt,setTileAttempt]=useState(0)
  const [tileError,setTileError]=useState(false)
  const [tilesLoaded,setTilesLoaded]=useState(false)
  const origin=validPoint(visit?.origin?.coordinates)?visit.origin.coordinates:null
  const destination=validPoint(visit?.location?.coordinates)?visit.location.coordinates:null
  const geometry=visit?.route?.geometry
  const facilities=useMemo(()=>fallbackHospitals.map(h=>({hospital:h,point:[Number(h.latitude),Number(h.longitude)]})).filter(x=>x.hospital.latitude!==null&&x.hospital.latitude!==undefined&&x.hospital.longitude!==null&&x.hospital.longitude!==undefined&&validPoint(x.point)),[fallbackHospitals])
  const hasJourney=Boolean(origin||destination)
  const center=destination||origin||facilities[0]?.point
  if(!center)return <div className="journey-map-unavailable" role="status"><MapPlaceholder/> <div><b>No map location is available</b><span>The patient, assigned facility, and hospital records contain no usable coordinates. No point has been fabricated.</span>{onRetry&&<button type="button" onClick={onRetry}>Retry location lookup</button>}</div></div>
  const routeLine=geometry?.length>1?geometry.map(([lon,lat])=>[lat,lon]):null
  return <div className="journey-map-frame" aria-label="Interactive nurse journey map">
    <MapContainer center={center} zoom={hasJourney?10:4} scrollWheelZoom keyboard zoomControl style={{height:'100%',width:'100%'}}>
      <TileLayer key={tileAttempt} attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors' url="https://tile.openstreetmap.org/{z}/{x}/{y}.png" eventHandlers={{load:()=>{setTilesLoaded(true);setTileError(false)},tileerror:()=>{setTileError(true);setTilesLoaded(false)}}}/>
      <FitJourney origin={origin} destination={destination} geometry={geometry} facilities={facilities}/>
      {routeLine&&<>
        <Polyline positions={routeLine} pathOptions={{color:'#fff',weight:8,opacity:.92,lineCap:'round',lineJoin:'round'}}/>
        <Polyline positions={routeLine} pathOptions={{color:'#176f91',weight:4,opacity:.96,lineCap:'round',lineJoin:'round'}}/>
      </>}
      {origin&&<CircleMarker center={origin} radius={9} pathOptions={{color:'#fff',weight:3,fillColor:'#087f83',fillOpacity:1}}>
        <Popup><b>{visit.origin.label}</b><br/>{visit.origin.precision}</Popup>
      </CircleMarker>}
      {destination&&<CircleMarker center={destination} radius={10} pathOptions={{color:'#fff',weight:3,fillColor:'#13845f',fillOpacity:1}}>
        <Popup><b>{visit.location.label}</b><br/>{visit.location.precision}</Popup>
      </CircleMarker>}
      {!destination&&facilities.map(({hospital,point})=><CircleMarker key={hospital.hospital_id} center={point} radius={7} pathOptions={{color:'#fff',weight:2.5,fillColor:'#256b9a',fillOpacity:1}}><Popup><b>{hospital.hospital_name}</b><br/>{[hospital.city,hospital.state].filter(Boolean).join(', ')}<br/>Hospital network reference; not a patient location.</Popup></CircleMarker>)}
    </MapContainer>
    {!tilesLoaded&&!tileError&&<div className="journey-map-loading" role="status">Loading interactive map tiles…</div>}
    {tileError&&<div className="journey-map-tile-error" role="alert"><b>Map tiles could not be loaded</b><span>Markers and route data remain available. Check the network and retry the basemap.</span><button type="button" onClick={()=>{setTilesLoaded(false);setTileError(false);setTileAttempt(v=>v+1)}}>Retry map tiles</button></div>}
    <div className="journey-map-legend" aria-label="Map legend">
      {origin&&<span><i className="journey-origin-dot"/>{visit.origin.label} · origin reference</span>}
      {destination&&<span><i className="journey-patient-dot"/>Patient visit location</span>}
      {routeLine&&<span><i className="journey-route-line"/>Estimated driving route</span>}
      {!destination&&facilities.length>0&&<span><i className="journey-facility-dot"/>Hospital network reference · not a patient location</span>}
    </div>
  </div>
}

function MapPlaceholder(){return <svg viewBox="0 0 44 44" aria-hidden="true"><path d="M22 39s13-12 13-23a13 13 0 1 0-26 0c0 11 13 23 13 23Z"/><circle cx="22" cy="16" r="4"/></svg>}
