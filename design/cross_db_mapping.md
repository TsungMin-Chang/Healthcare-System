| PostgreSQL source | Shared ID (PG primary key = Neo4j key property) | In Neo4j as |
| --- | --- | --- |
| `patient` | `patient_id` | node `:Patient` |
| `doctor` | `doctor_id` | node `:Doctor` |
| `specialty` | `specialty_code` | node `:Specialty` |
| `clinic` | `clinic_id` | node `:Clinic` |
| `area` | `area_id` | node `:Area` |
| `location` | `location_id` | node `:Location` |
| `patrol_car` | `patrol_car_id` | node `:PatrolCar` |
| `crew_member` | `crew_member_id` | node `:CrewMember` |
| `equipment` | `equipment_id` | node `:Equipment` |
| `doctor_slot` | `slot_id` | node `:TimeSlot` |
| `resource_unavailability` | `unavailability_id` | node `:Unavailability` |
| `appointment` | `appointment_id` | node `:Appointment` |
| `emergency_alert` | `alert_id` | node `:EmergencyAlert` |
| `trip` | `trip_id` | node `:Trip` |
| `route` | `route_id` | node `:Route` |
| `traffic_event` | `traffic_event_id` | node `:TrafficEvent` |
| `patient_location` | `patient_location_id` | `(:Patient)-[:LIVES_AT]->(:Location)` |
| `PostGIS: ST_Covers(area.geom, location.geom)` | endpoint ids | `(:Location)-[:IN_AREA]->(:Area)` |
| `clinic.location_id` | endpoint ids | `(:Clinic)-[:AT]->(:Location)` |
| `doctor.clinic_id` | endpoint ids | `(:Doctor)-[:WORKS_AT]->(:Clinic)` |
| `doctor.specialty_code` | endpoint ids | `(:Doctor)-[:HAS_SPECIALTY]->(:Specialty)` |
| `doctor.practice_area_id` | endpoint ids | `(:Doctor)-[:PRACTICES_IN]->(:Area)` |
| `doctor_slot.doctor_id` | endpoint ids | `(:Doctor)-[:HAS_SLOT]->(:TimeSlot)` |
| `diagnosis (aggregated: ids and dates only)` | endpoint ids | `(:Doctor)-[:TREATED]->(:Patient)` |
| `resource_unavailability.doctor_id` | endpoint ids | `(:Doctor)-[:HAS_UNAVAILABILITY]->(:Unavailability)` |
| `resource_unavailability.patrol_car_id` | endpoint ids | `(:PatrolCar)-[:HAS_UNAVAILABILITY]->(:Unavailability)` |
| `resource_unavailability.crew_member_id` | endpoint ids | `(:CrewMember)-[:HAS_UNAVAILABILITY]->(:Unavailability)` |
| `patrol_car.depot_location_id` | endpoint ids | `(:PatrolCar)-[:BASED_AT]->(:Location)` |
| `patrol_schedule` | `patrol_schedule_id` | `(:PatrolCar)-[:COVERS]->(:Area)` |
| `car_crew_assignment` | `assignment_id` | `(:PatrolCar)-[:STAFFED_BY]->(:CrewMember)` |
| `car_equipment` | `car_equipment_id` | `(:PatrolCar)-[:CARRIES]->(:Equipment)` |
| `appointment.patient_id` | endpoint ids | `(:Appointment)-[:FOR]->(:Patient)` |
| `appointment.doctor_id` | endpoint ids | `(:Appointment)-[:WITH]->(:Doctor)` |
| `appointment.slot_id` | endpoint ids | `(:Appointment)-[:USES]->(:TimeSlot)` |
| `appointment.patrol_car_id (home visits only)` | endpoint ids | `(:Appointment)-[:SERVED_BY]->(:PatrolCar)` |
| `appointment.location_id` | endpoint ids | `(:Appointment)-[:AT]->(:Location)` |
| `emergency_alert.patient_id` | endpoint ids | `(:EmergencyAlert)-[:FOR]->(:Patient)` |
| `emergency_alert.location_id` | endpoint ids | `(:EmergencyAlert)-[:AT]->(:Location)` |
| `dispatch` | `dispatch_id` | `(:EmergencyAlert)-[:DISPATCHED]->(:PatrolCar)` |
| `emergency_alert.assigned_doctor_id` | endpoint ids | `(:EmergencyAlert)-[:ASSIGNED_TO]->(:Doctor)` |
| `trip.patient_id` | endpoint ids | `(:Trip)-[:FOR]->(:Patient)` |
| `trip.patrol_car_id` | endpoint ids | `(:Trip)-[:BY]->(:PatrolCar)` |
| `trip.pickup_location_id` | endpoint ids | `(:Trip)-[:PICKUP_AT]->(:Location)` |
| `trip.destination_location_id` | endpoint ids | `(:Trip)-[:DROPOFF_AT]->(:Location)` |
| `trip.appointment_id` | endpoint ids | `(:Trip)-[:BRINGS_TO]->(:Appointment)` |
| `trip.alert_id` | endpoint ids | `(:Trip)-[:RESPONDS_TO]->(:EmergencyAlert)` |
| `route.patrol_car_id` | endpoint ids | `(:Route)-[:DRIVEN_BY]->(:PatrolCar)` |
| `route_stop (home visits)` | `route_stop_id` | `(:Route)-[:STOP]->(:Appointment)` |
| `route_stop (pickups and drop-offs)` | `route_stop_id` | `(:Route)-[:STOP]->(:Trip)` |
| `PostGIS: ST_Intersects(traffic_event.geom, route.geom)` | endpoint ids | `(:TrafficEvent)-[:AFFECTS]->(:Route)` |
